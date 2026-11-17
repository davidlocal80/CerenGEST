"""Copia del código (paquete de git) con rotación y frecuencia semanal."""

import shutil
import subprocess
from datetime import date

import pytest

from cerengest import mantenimiento as mant

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git no está instalado")


@pytest.fixture
def repo(tmp_path):
    raiz = tmp_path / "codigo"
    raiz.mkdir()
    git = ["git", "-C", str(raiz), "-c", "user.name=Prueba", "-c", "user.email=prueba@example.com"]
    subprocess.run(git + ["init", "-q"], check=True)
    (raiz / "a.txt").write_text("hola", encoding="utf-8")
    subprocess.run(git + ["add", "a.txt"], check=True)
    subprocess.run(git + ["commit", "-q", "-m", "primero"], check=True)
    return raiz


def test_copia_del_codigo_se_puede_clonar(repo, tmp_path):
    copia = mant.copia_codigo(tmp_path / "copias", date(2026, 11, 17), raiz=repo)
    assert copia.ruta == tmp_path / "copias" / "codigo" / "cerengest_2026-11-17.bundle"
    clon = tmp_path / "clon"
    subprocess.run(["git", "clone", "-q", str(copia.ruta), str(clon)], check=True)
    assert (clon / "a.txt").read_text(encoding="utf-8") == "hola"
    # La copia y el código están en el mismo disco: se avisa.
    assert copia.aviso and "mismo disco" in copia.aviso


def test_se_conservan_las_ocho_ultimas(repo, tmp_path):
    for dia in range(1, 11):
        mant.copia_codigo(tmp_path / "copias", date(2026, 10, dia), raiz=repo)
    nombres = [p.name for p in mant.listar_copias_codigo(tmp_path / "copias")]
    assert len(nombres) == 8 and nombres[0] == "cerengest_2026-10-10.bundle" and nombres[-1] == "cerengest_2026-10-03.bundle"
    assert not list((tmp_path / "copias" / "codigo").glob("*.parcial"))


def test_solo_una_copia_por_semana(repo, tmp_path):
    destino = tmp_path / "copias"
    assert mant.copia_codigo_si_toca(destino, date(2026, 11, 1), raiz=repo) is not None
    assert mant.copia_codigo_si_toca(destino, date(2026, 11, 7), raiz=repo) is None
    assert mant.copia_codigo_si_toca(destino, date(2026, 11, 8), raiz=repo) is not None


def test_sin_historial_no_hace_nada(tmp_path):
    assert mant.copia_codigo_si_toca(tmp_path / "copias", raiz=tmp_path) is None
    with pytest.raises(mant.ErrorMantenimiento, match="historial"):
        mant.copia_codigo(tmp_path / "copias", raiz=tmp_path)
