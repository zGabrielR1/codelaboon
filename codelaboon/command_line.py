"""Split a command typed by the user, keeping Windows paths intact."""

import os
import shlex


def split_command(text):
    if os.name != 'nt':
        return shlex.split(text)
    lexer = shlex.shlex(text, posix=True)
    lexer.whitespace_split, lexer.commenters = True, ''
    # A backslash separates folders here; it does not escape the next character.
    lexer.escape = ''
    return list(lexer)
