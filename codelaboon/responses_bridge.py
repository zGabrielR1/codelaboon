"""Responses protocol for native Codex clients over free chat providers."""
import hashlib
import json
import secrets
import time


def flat_name(namespace,name):
    """One function name for a namespaced tool; chat providers have no namespaces."""
    if not namespace:return name
    flat=namespace+'__'+name
    if len(flat)<=64:return flat  # The usual provider limit for a function name.
    return flat[:55]+'_'+hashlib.sha256(flat.encode()).hexdigest()[:8]


def _declared(body):
    """Every tool Codex offers as (chat name, namespace, tool). It groups MCP tools in namespaces."""
    for tool in body.get('tools',[]):
        if tool.get('type')=='namespace':
            for inner in tool.get('tools',[]):
                yield flat_name(tool.get('name'),inner['name']),tool.get('name'),inner
        elif tool.get('type') in ('function','custom'):
            yield tool['name'],None,tool


def _named(body):
    """How a chat tool name is given back to Codex."""
    return {flat:{'namespace':namespace,'name':tool['name']} for flat,namespace,tool in _declared(body) if namespace}


def to_chat(body):
    messages=[]
    if body.get('instructions'): messages.append({'role':'system','content':body['instructions']})
    inputs=body.get('input',[])
    if isinstance(inputs,str): inputs=[{'role':'user','content':inputs}]
    for item in inputs:
        kind=item.get('type','message')
        if kind=='message':
            content=item.get('content','')
            if isinstance(content,list):
                content=[{'type':'text','text':part.get('text','')} if part['type'] in ('input_text','output_text') else
                         {'type':'image_url','image_url':{'url':part['image_url']}} for part in content
                         if part['type'] in ('input_text','output_text','input_image')]
            messages.append({'role':item.get('role','user'),'content':content})
        elif kind in ('function_call','custom_tool_call'):
            arguments=item.get('arguments') if kind=='function_call' else json.dumps({'input':item.get('input','')})
            messages.append({'role':'assistant','content':None,'tool_calls':[{'id':item['call_id'],'type':'function',
                             'function':{'name':flat_name(item.get('namespace'),item['name']),'arguments':arguments or '{}'}}]})
        elif kind in ('function_call_output','custom_tool_call_output'):
            output=item.get('output','')
            messages.append({'role':'tool','tool_call_id':item['call_id'],'content':output if isinstance(output,str) else json.dumps(output)})
    tools=[]
    for flat,_,tool in _declared(body):
        parameters=tool.get('parameters',{'type':'object','properties':{'input':{'type':'string'}},'required':['input']})
        tools.append({'type':'function','function':{'name':flat,'description':tool.get('description',''), 'parameters':parameters}})
    # Preserve the client's streaming request: the upstream reply is then
    # translated delta-by-delta instead of buffered to a single document.
    result={'model':body['model'],'messages':messages,'stream':bool(body.get('stream')),'max_tokens':body.get('max_output_tokens',4096)}
    if tools: result['tools']=tools
    return result


def _usage(data):
    usage = data.get('usage', {}) if isinstance(data, dict) else {}
    if not isinstance(usage, dict):
        usage = {}
    return {'input_tokens': usage.get('prompt_tokens', 0),
            'output_tokens': usage.get('completion_tokens', 0),
            'total_tokens': usage.get('total_tokens', 0)}


def _delta_text(value):
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return ''.join(part.get('text', '') for part in value
                       if isinstance(part, dict) and part.get('type') in ('text', 'output_text'))
    return ''


class ResponsesResponse:
    codelaboon_google_oauth=False
    def __init__(self,response,body):
        self.response=response;self.body=body;self.status_code=response.status_code
        self.headers={'Content-Type':'text/event-stream' if body.get('stream') and self.status_code<400 else 'application/json'}
    def close(self): self.response.close()

    def _document(self, data):
        message=data['choices'][0]['message'];output=[]
        if message.get('content'):
            output.append({'id':'msg_'+secrets.token_hex(8),'type':'message','role':'assistant','status':'completed',
                           'content':[{'type':'output_text','text':message['content'],'annotations':[]}]})
        custom={flat for flat,_,tool in _declared(self.body) if tool['type']=='custom'}
        named=_named(self.body)
        for call in message.get('tool_calls',[]):
            function=call['function'];item={'id':'fc_'+secrets.token_hex(8),'call_id':call['id'],'status':'completed','name':function['name']}
            if function['name'] in custom:
                try:
                    parsed=json.loads(function['arguments']).get('input','')
                except (ValueError, TypeError, AttributeError):
                    parsed=function['arguments']
                item.update(type='custom_tool_call',input=parsed)
            else:item.update(type='function_call',arguments=function['arguments'])
            item.update(named.get(function['name'],{}))
            output.append(item)
        return {'id':'resp_'+secrets.token_hex(8),'object':'response','created_at':int(time.time()),'status':'completed',
                'model':self.body['model'],'output':output,'usage':_usage(data)}

    def json(self):
        data=self.response.json()
        if self.status_code>=400:return data
        return self._document(data)

    def _synthetic_events(self, document):
        sequence=0
        def event(kind,**data):
            nonlocal sequence
            sequence+=1
            return ('event: '+kind+'\ndata: '+json.dumps({'type':kind,'sequence_number':sequence,**data})+'\n\n').encode()
        yield event('response.created',response={**document,'status':'in_progress','output':[]})
        for index,item in enumerate(document['output']):
            yield event('response.output_item.added',output_index=index,item={**item,'status':'in_progress'})
            if item['type']=='message':
                part=item['content'][0]
                yield event('response.content_part.added',output_index=index,item_id=item['id'],content_index=0,part={**part,'text':''})
                yield event('response.output_text.delta',output_index=index,item_id=item['id'],content_index=0,delta=part['text'])
                yield event('response.output_text.done',output_index=index,item_id=item['id'],content_index=0,text=part['text'])
                yield event('response.content_part.done',output_index=index,item_id=item['id'],content_index=0,part=part)
            yield event('response.output_item.done',output_index=index,item=item)
        yield event('response.completed',response=document)

    def iter_content(self,chunk_size=None):
        if not self.body.get('stream') or self.status_code>=400:
            yield json.dumps(self.json()).encode();return
        yield from self._live_events()

    def _live_events(self):
        from codelaboon.streaming import iter_text_lines
        sequence=0
        def event(kind,**data):
            nonlocal sequence
            sequence+=1
            return ('event: '+kind+'\ndata: '+json.dumps({'type':kind,'sequence_number':sequence,**data})+'\n\n').encode()
        response_id='resp_'+secrets.token_hex(8)
        created=False;mode=None;json_lines=[];error=None
        text_open=False;text_parts=[];message_item=None;message_index=None
        tools={};tool_order=[];next_index=0
        usage={};finish=None;done_seen=False;consumed=False
        custom={flat for flat,_,tool in _declared(self.body) if tool['type']=='custom'}
        named=_named(self.body)

        def opened():
            nonlocal created
            if created:return
            created=True
            yield event('response.created',response={'id':response_id,'object':'response','created_at':int(time.time()),
                        'status':'in_progress','model':self.body['model'],'output':[]})

        def close_text():
            nonlocal text_open
            if not text_open:return None
            text_open=False
            yield event('response.output_text.done',output_index=message_index,item_id=message_item['id'],content_index=0,text=''.join(text_parts))
            yield event('response.content_part.done',output_index=message_index,item_id=message_item['id'],content_index=0,
                        part={'type':'output_text','text':''.join(text_parts),'annotations':[]})
            yield event('response.output_item.done',output_index=message_index,
                        item={**message_item,'status':'completed','content':[{'type':'output_text','text':''.join(text_parts),'annotations':[]}]})
        try:
            for line in iter_text_lines(self.response):
                stripped=line.strip()
                if mode is None:
                    if not stripped:continue
                    consumed=True
                    if stripped.startswith('data:'):mode='sse'
                    else:mode='json';json_lines.append(line);continue
                elif mode=='json':
                    json_lines.append(line);continue
                if not line.startswith('data:'):continue
                raw=line[5:].strip()
                if raw=='[DONE]':done_seen=True;break
                try:data=json.loads(raw)
                except (ValueError,TypeError):continue
                if not isinstance(data,dict):continue
                if data.get('error'):
                    error=str(data['error']);break
                if isinstance(data.get('usage'),dict):usage=data['usage']
                for choice in data.get('choices',[]) or []:
                    if not isinstance(choice,dict):continue
                    delta=choice.get('delta') or {}
                    if not isinstance(delta,dict):continue
                    text=_delta_text(delta.get('content'))
                    if text:
                        yield from opened()
                        if not text_open:
                            if message_item is None:
                                message_index=next_index;next_index+=1
                                message_item={'id':'msg_'+secrets.token_hex(8),'type':'message','role':'assistant','status':'in_progress','content':[]}
                                yield event('response.output_item.added',output_index=message_index,item=message_item)
                            text_open=True
                            yield event('response.content_part.added',output_index=message_index,item_id=message_item['id'],content_index=0,
                                        part={'type':'output_text','text':'','annotations':[]})
                        text_parts.append(text)
                        yield event('response.output_text.delta',output_index=message_index,item_id=message_item['id'],content_index=0,delta=text)
                    for call in delta.get('tool_calls',[]) or []:
                        if not isinstance(call,dict):continue
                        slot=tools.get(call.get('index',0))
                        if slot is None:
                            yield from opened()
                            yield from close_text()
                            slot={'index':next_index,'id':'','name':'','arguments':''}
                            next_index+=1
                            tools[call.get('index',0)]=slot;tool_order.append(slot)
                        function=call.get('function') or {}
                        if not isinstance(function,dict):function={}
                        slot['id']+=call.get('id') or ''
                        slot['name']+=function.get('name') or ''
                        fragment=function.get('arguments') or ''
                        slot['arguments']+=fragment
                        if 'item_id' not in slot:
                            slot['item_id']='fc_'+secrets.token_hex(8)
                            if slot['name'] in custom:
                                placeholder={'id':slot['item_id'],'type':'custom_tool_call','call_id':slot['id'],'name':slot['name'],'input':'','status':'in_progress'}
                            else:
                                placeholder={'id':slot['item_id'],'type':'function_call','call_id':slot['id'],'name':slot['name'],'arguments':'','status':'in_progress'}
                            placeholder.update(named.get(slot['name'],{}))
                            slot['placeholder']=placeholder
                            yield event('response.output_item.added',output_index=slot['index'],item=placeholder)
                        if fragment and slot['name'] not in custom:
                            yield event('response.function_call_arguments.delta',output_index=slot['index'],item_id=slot['item_id'],delta=fragment)
                    finish=choice.get('finish_reason') or finish
        except (TypeError, AttributeError):
            if consumed or created:
                yield event('error',code='server_error',message='Upstream stream could not be read',param=None)
                return
            # A non-streaming/fake upstream: fall back to one synthetic stream.
            yield from self._synthetic_events(self.json())
            return
        if mode=='json':
            try:
                document=self._document(json.loads(''.join(json_lines)))
            except (ValueError,TypeError,KeyError):
                yield event('error',code='server_error',message='Upstream returned an invalid response',param=None)
                return
            yield from self._synthetic_events(document)
            return
        if error:
            yield event('error',code='server_error',message=error,param=None)
            return
        if mode is None:
            yield event('error',code='server_error',message='Upstream stream ended without a reply',param=None)
            return
        if finish is None and not done_seen:
            yield event('error',code='server_error',message='Upstream stream ended without a completion marker',param=None)
            return
        yield from opened()
        yield from close_text()
        output=[]
        if message_item is not None:
            output.append((message_index,{'id':message_item['id'],'type':'message','role':'assistant','status':'completed',
                        'content':[{'type':'output_text','text':''.join(text_parts),'annotations':[]}]}))
        for slot in tool_order:
            if slot['name'] in custom:
                try:
                    parsed=json.loads(slot['arguments'] or '{}').get('input','')
                except (ValueError,TypeError,AttributeError):
                    parsed=slot['arguments']
                item={'id':slot.get('item_id','fc_'+secrets.token_hex(8)),'type':'custom_tool_call','call_id':slot['id'],
                      'name':slot['name'],'input':parsed,'status':'completed'}
                yield event('response.custom_tool_call_input.done',output_index=slot['index'],item_id=item['id'],input=parsed)
            else:
                item={'id':slot.get('item_id','fc_'+secrets.token_hex(8)),'type':'function_call','call_id':slot['id'],
                      'name':slot['name'],'arguments':slot['arguments'],'status':'completed'}
                item.update(named.get(slot['name'],{}))
                yield event('response.function_call_arguments.done',output_index=slot['index'],item_id=item['id'],
                            name=item['name'],arguments=slot['arguments'])
            yield event('response.output_item.done',output_index=slot['index'],item=item)
            output.append((slot['index'],item))
        document={'id':response_id,'object':'response','created_at':int(time.time()),'status':'completed',
                  'model':self.body['model'],'output':[item for _,item in sorted(output)],'usage':_usage({'usage':usage})}
        yield event('response.completed',response=document)
