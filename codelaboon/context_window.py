"""How much each model can read, taken from its provider's model list when it says."""

# The names different model lists give the same figure.
KEYS = ('context_length', 'context_window', 'max_context_length', 'max_model_len', 'inputTokenLimit',
        'max_input_tokens')


def sizes(provider):
    """{model: tokens} for the models this provider described in its last model list."""
    found = {}
    rows = getattr(provider, 'catalog_rows', None)
    for row in rows if isinstance(rows, list) else []:
        for key in KEYS:
            value = row.get(key)
            if type(value) is int and 2048 <= value <= 4_000_000:
                found[row.get('id')] = value
                break
    return found


def window(row):
    """The window to give an engine for a gateway model row."""
    return row.get('context') or (8192 if row['id'].startswith('local/') else 32768)


# How providers word a refusal because the conversation does not fit.
TOO_LONG = ('context length', 'context_length', 'maximum context', 'context window', 'prompt is too long',
            'prompt is too large', 'too many tokens', 'reduce the length')


def too_long(status, text):
    """True when a failure says the request was larger than the model can read."""
    if status == 413:
        return True
    return status in (0, 200, 400, 422) and isinstance(text, str) and any(mark in text.lower() for mark in TOO_LONG)


def known(provider, model):
    """The extra field of a gateway model row, empty when the size is unknown."""
    value = sizes(provider).get(model)
    return {'context': value} if value else {}
