"""Type SQLAlchemy `vector(n)` de pgvector, sans dépendance au paquet Python `pgvector`.

Un vecteur circule sous sa forme texte pgvector (`[0.1,0.2,...]`) : psycopg2 l'envoie comme un
littéral, PostgreSQL le convertit vers la colonne `vector` (INSERT / UPDATE) ou via
`CAST(:q AS vector)` dans les requêtes.
"""

from collections.abc import Sequence

from sqlalchemy.types import UserDefinedType


def litteral(valeurs: Sequence[float]) -> str:
    """Forme texte pgvector d'un vecteur (7 chiffres significatifs : précision d'un float32)."""
    return "[" + ",".join(f"{float(x):.7g}" for x in valeurs) + "]"


def depuis_litteral(texte: str) -> list[float]:
    return [float(x) for x in texte.strip("[]").split(",") if x]


class Vecteur(UserDefinedType):
    cache_ok = True

    def __init__(self, dimension: int):
        self.dimension = dimension

    def get_col_spec(self, **_kw) -> str:
        return f"vector({self.dimension})"

    def bind_processor(self, dialect):
        def traiter(valeur):
            if valeur is None or isinstance(valeur, str):
                return valeur
            if len(valeur) != self.dimension:
                raise ValueError(f"vecteur de dimension {len(valeur)} au lieu de {self.dimension}")
            return litteral(valeur)
        return traiter

    def result_processor(self, dialect, coltype):
        def traiter(valeur):
            return None if valeur is None else depuis_litteral(valeur)
        return traiter
