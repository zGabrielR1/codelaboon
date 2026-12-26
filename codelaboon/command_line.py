"""Split a command typed by the user, keeping Windows paths intact."""

from argparse import ArgumentTypeError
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


def port_number(text):
    """An argparse type for a port another program will be told to use."""
    if not text.isdecimal() or not 1 <= int(text) <= 65535:
        raise ArgumentTypeError(f'{text!r} is not a port; use a number from 1 to 65535')
    return int(text)
