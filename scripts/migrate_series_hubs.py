"""Migració one-shot: nota principal (hub) amb frontmatter per a totes les
sèries de `Persones/` i `Proveïdors/`.

L'app només crea hubs automàticament a `Projectes/` (`ensure_project_hubs`).
Aquest script deixa també cada persona i cada proveïdor amb `<X>/<X>.md` i
frontmatter `type: hub`, `tipus: persona|proveïdor`, `aliases: []`, perquè
siguin destí dels links `[[X]]` i cercables per tipus.

Per a cada sèrie:
- sense hub → el crea amb la plantilla de `ObsidianWriter.project_hub_content`;
- hub buit (0 bytes, e.g. creat clicant un link a Obsidian) → l'omple igual;
- hub amb contingut però sense frontmatter → **només** hi prepèn el
  frontmatter (el contingut existent no es toca);
- hub que ja comença amb `---` → no es toca (idempotent).

Sèrie = carpeta directa del top-level, o sub-carpeta niu amb `Reunions/` o
`Correus/`. Se salten plantilles `x…`, ocultes i subcarpetes estructurals.
Els noms de fulla duplicats (el link `[[X]]` seria ambigu i l'etiqueta Gmail
col·lisiona) se salten i es llisten: cal resoldre'ls a mà.

Per defecte fa un **dry-run**; cal `--apply` per escriure.

Executar amb:
    uv run python scripts/migrate_series_hubs.py            # dry-run
    uv run python scripts/migrate_series_hubs.py --apply    # escriu
"""
import argparse
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent  # arrel del repo
sys.path.insert(0, str(ROOT / "src"))

load_dotenv(ROOT / ".env")

from obsidian_writer import ObsidianWriter  # noqa: E402

# Top-level → valor de `tipus` al frontmatter del hub.
TIPUS_PER_TOP_LEVEL = {'Persones': 'persona', 'Proveïdors': 'proveïdor'}

_STRUCTURAL = ObsidianWriter._HUB_STRUCTURAL_SUBFOLDERS


def find_series(vault: Path) -> tuple[list[tuple[Path, str]], dict[str, list[Path]]]:
    """Retorna ([(carpeta_sèrie, tipus)], {nom_duplicat: [carpetes]}).
    Les sèries amb nom de fulla duplicat no surten a la primera llista."""
    reunions = Path(vault) / 'Reunions'
    found: list[tuple[Path, str]] = []

    def walk(d: Path, root: Path, tipus: str):
        for sub in sorted(d.iterdir()):
            if (not sub.is_dir() or sub.name.startswith(('x', '.'))
                    or sub.name in _STRUCTURAL):
                continue
            if d == root or (sub / 'Reunions').is_dir() or (sub / 'Correus').is_dir():
                found.append((sub, tipus))
                walk(sub, root, tipus)

    for top, tipus in TIPUS_PER_TOP_LEVEL.items():
        root = reunions / top
        if root.is_dir():
            walk(root, root, tipus)

    by_name: dict[str, list[Path]] = {}
    for d, _ in found:
        by_name.setdefault(d.name, []).append(d)
    duplicates = {n: ds for n, ds in by_name.items() if len(ds) > 1}
    series = [(d, t) for d, t in found if d.name not in duplicates]
    return series, duplicates


def build_frontmatter(tipus: str) -> str:
    """Mateix format que la plantilla de hub."""
    return f"---\ntype: hub\ntipus: {tipus}\naliases: []\n---\n"


def migrate(vault: Path, apply: bool, log=print) -> dict[str, int]:
    """Retorna comptadors: created, filled, prepended, ok, duplicates."""
    counts = dict(created=0, filled=0, prepended=0, ok=0, duplicates=0)
    series, duplicates = find_series(vault)
    for series_dir, tipus in series:
        hub = series_dir / f'{series_dir.name}.md'
        rel = hub.relative_to(vault)
        if not hub.exists() or hub.stat().st_size == 0:
            key = 'filled' if hub.exists() else 'created'
            counts[key] += 1
            log(f"  {'~ omple ' if key == 'filled' else '+ crea  '} {rel}  ({tipus})")
            if apply:
                hub.write_text(ObsidianWriter.project_hub_content(series_dir, tipus),
                               encoding='utf-8')
            continue
        content = hub.read_text(encoding='utf-8')
        if content.startswith('---'):
            counts['ok'] += 1
            continue
        counts['prepended'] += 1
        log(f"  ^ frontm. {rel}  ({tipus})")
        if apply:
            hub.write_text(build_frontmatter(tipus) + content, encoding='utf-8')
    for name, dirs in duplicates.items():
        counts['duplicates'] += 1
        log(f"  ! nom duplicat '{name}' (no es toca): "
            + ', '.join(str(d.relative_to(vault)) for d in dirs))
    return counts


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true',
                        help="Escriu els canvis (per defecte només dry-run).")
    args = parser.parse_args()

    vault = os.getenv('OBSIDIAN_VAULT_PATH')
    if not vault:
        print("Error: OBSIDIAN_VAULT_PATH no configurat al .env", file=sys.stderr)
        return 1

    mode = "APLICANT" if args.apply else "DRY-RUN (res s'escriu; --apply per aplicar)"
    print(f"Vault: {vault}\nMode: {mode}\n")
    c = migrate(Path(vault), args.apply)
    print(f"\n{c['created']} a crear, {c['filled']} buits a omplir, "
          f"{c['prepended']} amb frontmatter a afegir, {c['ok']} ja correctes, "
          f"{c['duplicates']} noms duplicats saltats.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
