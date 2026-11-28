import os
import re
from pathlib import Path

# ==========================================================
# CONFIGURATION
# ==========================================================

ROOT = Path(__file__).parent.resolve()
OUTPUT = ROOT / "all.txt"

# Dossiers à EXCLURE complètement
EXCLUDE_DIRS = {
    # Version control
    ".git",
    ".github",
    ".vs",
    ".idea",
    ".vscode",
    
    # Node.js / Frontend
    "node_modules",
    ".next",
    "dist",
    "build",
    "coverage",
    ".tanstack",        # Cache TanStack
    "dist-ssr",         # SSR build
    
    # Backend Python
    "__pycache__",
    "venv",
    ".venv",
    "migrations",       # DB migrations (générés)
    
    # Cache / Temp
    ".turbo",
    ".cache",
    ".angular",
    "tmp",              # Dossier temporaire
    "temp",
    
    # Binaries
    "bin",
    "obj",
    "lib",
    
    # Tests (optionnel - commentez si besoin)
    # "tests",
    # "test",
    "__tests__",
}

# Fichiers à EXCLURE
EXCLUDE_FILES = {
    # Lock files
    "package-lock.json",
    "pnpm-lock.yaml",
    "yarn.lock",
    "poetry.lock",
    "requirements.txt",  # Garder seulement si nécessaire
    
    # Generated files
    "routeTree.gen.ts",   # Généré par TanStack Router
    "drain3_state.json",  # État généré par Drain3
    
    # Config (peu de valeur pour l'IA)
    "tsconfig.json",
    "tsconfig.app.json",
    "tsconfig.node.json",
    "vite.config.ts",
    "eslint.config.js",
    "knip.config.ts",
    "components.json",
    "cz.yaml",
    "netlify.toml",
    "pytest.ini",
    "docker-compose.yml",
    
    # History / Logs
    ".aider.chat.history.md",
    
    # Documentation (optionnel - commentez si besoin)
    # "README.md",
    # "CHANGELOG.md",
    # "PROJECT_SUMMARY.md",
}

# Extensions à INCLURE (code source uniquement)
ALLOWED_EXTENSIONS = {
    # Python
    ".py",
    
    # JavaScript / TypeScript
    ".js",
    ".jsx",
    ".ts",
    ".tsx",
    
    # Styles
    ".css",
    ".scss",
    ".sass",
    ".less",
    
    # HTML
    ".html",
    
    # C#
    ".cs",
    ".csproj",
    ".sln",
    ".props",
    ".targets",
    ".razor",
    ".cshtml",
    ".resx",
    
    # Java
    ".java",
    
    # C / C++
    ".c",
    ".cpp",
    ".h",
    ".hpp",
    
    # PHP
    ".php",
    
    # Go
    ".go",
    
    # Rust
    ".rs",
    
    # Config (utiles)
    ".json",
    ".xml",
    ".yml",
    ".yaml",
    ".toml",
    ".ini",
    ".cfg",
    ".config",
    
    # Database
    ".sql",
    ".prisma",
    
    # Environment
    ".env",
    ".env.example",
}

# ==========================================================
# FILTRE
# ==========================================================

def should_include(file_path):
    """Vérifie si le fichier doit être inclus"""
    
    parts = file_path.parts
    
    # Exclure les dossiers
    for p in parts:
        if p in EXCLUDE_DIRS:
            return False
    
    # Exclure les fichiers
    if file_path.name in EXCLUDE_FILES:
        return False
    
    # Vérifier l'extension
    return file_path.suffix.lower() in ALLOWED_EXTENSIONS

# ==========================================================
# IMPORTS
# ==========================================================

IMPORT_PATTERNS = [
    # Python
    r'^\s*import\s+.+',
    r'^\s*from\s+.+\s+import\s+.+',
    
    # TypeScript / React
    r'^\s*import\s+.+from\s+[\'"].+[\'"]',
    r'^\s*import\s+[\'"].+[\'"]',
    
    # NodeJS
    r'^\s*const\s+.+require\(.+\)',
    r'^\s*let\s+.+require\(.+\)',
    r'^\s*var\s+.+require\(.+\)',
    
    # C#
    r'^\s*using\s+.+;',
    r'^\s*global\s+using\s+.+;',
    
    # C++
    r'^\s*#include\s+.+',
]

def extract_imports(content):
    """Extrait les imports du code"""
    
    imports = []
    
    for line in content.splitlines():
        txt = line.strip()
        
        for p in IMPORT_PATTERNS:
            if re.match(p, txt):
                imports.append(txt)
                break
    
    return imports

# ==========================================================
# TREE
# ==========================================================

def build_tree():
    """Génère l'arborescence du projet"""
    
    lines = []
    
    for root, dirs, files in os.walk(ROOT):
        # Filtrer les dossiers exclus
        dirs[:] = sorted([d for d in dirs if d not in EXCLUDE_DIRS])
        
        level = len(Path(root).relative_to(ROOT).parts)
        indent = "    " * level
        folder = Path(root).name if level else ROOT.name
        
        lines.append(f"{indent}{folder}/")
        
        for file in sorted(files):
            path = Path(root) / file
            if should_include(path.relative_to(ROOT)):
                lines.append(f"{indent}    {file}")
    
    return "\n".join(lines)

# ==========================================================
# MAIN
# ==========================================================

def main():
    """Fonction principale"""
    
    print("\n" + "=" * 60)
    print("GENERATING PROJECT CONTEXT")
    print("=" * 60)
    print(f"Root: {ROOT}")
    print(f"Output: {OUTPUT}")
    print("=" * 60 + "\n")
    
    files_to_process = []
    
    # Collecter les fichiers
    for root, dirs, filenames in os.walk(ROOT):
        dirs[:] = sorted([d for d in dirs if d not in EXCLUDE_DIRS])
        
        for filename in filenames:
            path = Path(root) / filename
            rel = path.relative_to(ROOT)
            
            if should_include(rel):
                files_to_process.append(rel)
    
    files_to_process.sort()
    
    print(f"Found {len(files_to_process)} files to process\n")
    
    with open(OUTPUT, "w", encoding="utf8") as out:
        
        # Écrire la structure
        out.write("=" * 120 + "\n")
        out.write("PROJECT STRUCTURE\n")
        out.write("=" * 120 + "\n\n")
        out.write(build_tree())
        out.write("\n\n\n")
        
        # Écrire chaque fichier
        count = 0
        for rel in files_to_process:
            path = ROOT / rel
            
            try:
                content = path.read_text(encoding="utf8", errors="ignore")
            except Exception as e:
                print(f"⚠️  Skipping {rel} (error reading)")
                continue
            
            imports = extract_imports(content)
            
            # Écrire l'en-tête du fichier
            out.write("=" * 120 + "\n")
            out.write(f"FILE : {rel.as_posix()}\n")
            out.write("=" * 120 + "\n\n")
            
            # Écrire les dépendances
            out.write("DEPENDENCIES\n")
            out.write("-" * 120 + "\n")
            if imports:
                for imp in imports:
                    out.write(imp + "\n")
            else:
                out.write("(none)\n")
            out.write("\n")
            
            # Écrire le code
            out.write("CODE\n")
            out.write("-" * 120 + "\n\n")
            out.write(content)
            out.write("\n\n\n")
            
            count += 1
            if count % 50 == 0:
                print(f"Processed {count}/{len(files_to_process)} files")
    
    print("\n" + "=" * 60)
    print("✅ DONE!")
    print(f"Generated file: {OUTPUT}")
    print(f"Total files processed: {count}")
    print(f"File size: {OUTPUT.stat().st_size / (1024*1024):.2f} MB")
    print("=" * 60 + "\n")

if __name__ == "__main__":
    main()