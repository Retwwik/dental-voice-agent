"""Input types shared by several features."""

from typing import Annotated

from pydantic import StringConstraints

# Control characters are refused; Postgres text cannot store NUL.
ShortText = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=120, pattern=r"^[^\x00-\x1f\x7f]+$"
    ),
]
LanguageCode = Annotated[str, StringConstraints(pattern=r"^[a-z]{2,3}(-[A-Z]{2})?$")]
# A format check only, limited to ASCII so that lowercasing means the same here and in Postgres.
Email = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        to_lower=True,
        max_length=254,
        pattern=r"^[!-?A-~]+@[!-?A-~]+\.[!-?A-~]+$",
    ),
]
NewPassword = Annotated[str, StringConstraints(min_length=12, max_length=128)]
