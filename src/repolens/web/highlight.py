"""Cited code in coloured pieces, so the page needs no JavaScript highlighter."""

from functools import lru_cache
from pathlib import PurePosixPath

from pygments.lexers.javascript import TypeScriptLexer
from pygments.lexers.python import PythonLexer
from pygments.token import Comment, Keyword, Name, Number, Operator, String

LEXERS = {".py": PythonLexer, ".ts": TypeScriptLexer, ".tsx": TypeScriptLexer}

# The page's class for each kind of token, `t-k` for "k". Any other token has no colour.
KINDS = (
    (Comment, "c"),
    (String, "s"),
    (Keyword, "k"),
    (Operator.Word, "k"),
    (Name.Function, "f"),
    (Name.Class, "f"),
    (Name.Decorator, "d"),
    (Number, "n"),
    (Name.Builtin, "b"),
)

type Line = list[tuple[str, str]]
"""The (kind, text) pieces of a line, which join to the line itself."""


@lru_cache(maxsize=512)
def highlight(code: str, path: str) -> list[Line]:
    """The lines of `code` in pieces, by the language of the file at `path`."""
    lexer = LEXERS.get(PurePosixPath(path).suffix)
    if lexer is None:
        return [[("", line)] if line else [] for line in code.split("\n")]
    lines: list[Line] = [[]]
    for token, text in lexer(stripnl=False, ensurenl=False).get_tokens(code):
        kind = next((kind for parent, kind in KINDS if token in parent), "")
        for i, part in enumerate(text.split("\n")):
            if i:
                lines.append([])
            if not part:
                continue
            line = lines[-1]
            if line and line[-1][0] == kind:
                line[-1] = (kind, line[-1][1] + part)
            else:
                line.append((kind, part))
    return lines
