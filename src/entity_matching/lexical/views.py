import re
import unicodedata

VIEW_VERSION = "catalog_lexical_views.v1"

TOKEN_PATTERN = re.compile(r"[^\W_]+", re.UNICODE)


def accent_folded_view(preserving_view: str) -> str:
    replaced = preserving_view.replace("\u0111", "d").replace("\u0110", "D")
    decomposed = unicodedata.normalize("NFD", replaced)
    stripped = "".join(char for char in decomposed if not unicodedata.combining(char))
    return unicodedata.normalize("NFC", stripped)


def match_expression(view_text: str) -> str:
    tokens = dict.fromkeys(TOKEN_PATTERN.findall(view_text))
    return " OR ".join('"' + token.replace('"', '""') + '"' for token in tokens)
