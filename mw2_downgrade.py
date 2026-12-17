"""
mw2_downgrade.py — Downgrader 32-bit do MW2 (2009) para Windows

Detecta instalações 64-bit do Call of Duty: Modern Warfare 2 (2009),
baixa os últimos arquivos 32-bit dos depots via DepotDownloader (incluso)
e junta tudo na pasta do jogo (ou numa pasta separada downgrade/), para
que clients 32-bit como o IW4x continuem funcionando.

Criado por Caikera.
Inspirado no MW3 Downgrader de GalvarinoDev (https://github.com/GalvarinoDev/MW3Downgrader).

Funciona no Windows 10/11. Não precisa de Python instalado quando
compilado com PyInstaller (--onefile --add-binary DepotDownloader.exe).

DepotDownloader por SteamRE — https://github.com/SteamRE/DepotDownloader
Licença MIT. Incluído conforme os termos da licença.
"""

import ctypes
import os
import re
import shutil
import struct
import subprocess
import sys
import winreg

# ── Versão ───────────────────────────────────────────────────────────────────

VERSION = "0.1.1"
AUTHOR  = "Caikera"

# ── Saída em UTF-8 ───────────────────────────────────────────────────────────
# Garante que acentos, a moldura do banner e o QR code saiam certos mesmo
# quando o Python usa a codificação antiga do Windows (cp1252), por exemplo
# com a saída redirecionada para um arquivo ou outro programa.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

# ── Cores ANSI (Terminal do Windows 10+) ─────────────────────────────────────

def _enable_ansi():
    try:
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.GetStdHandle(-11)  # STD_OUTPUT_HANDLE
        mode = ctypes.c_ulong()
        kernel32.GetConsoleMode(handle, ctypes.byref(mode))
        kernel32.SetConsoleMode(handle, mode.value | 0x0004)  # ENABLE_VIRTUAL_TERMINAL_PROCESSING
    except Exception:
        pass

_enable_ansi()

class C:
    """Códigos de cor ANSI."""
    RESET  = "\033[0m"
    BOLD   = "\033[1m"
    RED    = "\033[91m"
    GREEN  = "\033[92m"
    YELLOW = "\033[93m"
    CYAN   = "\033[96m"
    DIM    = "\033[2m"


# ── Constantes ───────────────────────────────────────────────────────────────

# Appids da Steam do MW2 (2009)
IW4_APPIDS = {
    "10190": "Multiplayer",
    "10180": "Call of Duty: Modern Warfare 2",
}

# Últimos manifests 32-bit conhecidos.
# Cada entrada: (app usado no download, id do depot, id do manifest)
#   10181, 10182 e 10183 ficam no app 10180
#   10183 = depot do idioma inglês
#   10184 fica no app 10190 (Multiplayer)
IW4_DEPOTS = (
    {"app": 10180, "depot": 10181, "manifest": "1821736774583109547"},
    {"app": 10180, "depot": 10182, "manifest": "4063260329988186194"},
    {"app": 10180, "depot": 10183, "manifest": "8707803059832053468"},
    {"app": 10190, "depot": 10184, "manifest": "908433931108303658"},
)

# DLCs. Cada pacote é um produto pago separado na Steam, com o conteúdo
# num único depot do app 10190. O DepotDownloader só consegue baixar se a
# conta logada tiver comprado a DLC.
#
# A detecção procura os arquivos .ff dos mapas de cada pacote em qualquer
# subpasta de zone/. Se faltar algum, a DLC é oferecida para download.
# Obs.: a relação depot -> pacote (10195 = Stimulus, 10196 = Resurgence)
# segue a ordem de lançamento; se estiver trocada, só os nomes mostrados
# ficam invertidos, o download funciona igual.
IW4_DLC = {
    "1": {
        "name": "Stimulus Package",
        "app": 10190, "depot": 10195,
        "manifest": "4404426848645331640",
        # Bailout, Salvage, Storm, Carnival, Crash
        "maps": ("mp_complex", "mp_compact", "mp_storm", "mp_abandon", "mp_crash"),
    },
    "2": {
        "name": "Resurgence Pack",
        "app": 10190, "depot": 10196,
        "manifest": "1027296475802215551",
        # Strike, Vacant, Trailer Park, Fuel, Overgrown
        "maps": ("mp_strike", "mp_vacant", "mp_trailerpark", "mp_fuel2", "mp_overgrown"),
    },
}


def _zone_files(game_dir: str) -> set[str]:
    """Nomes (em minúsculas) de todos os arquivos dentro de zone/, em qualquer subpasta."""
    names = set()
    for _, _, filenames in os.walk(os.path.join(game_dir, "zone")):
        names.update(f.lower() for f in filenames)
    return names


def detect_dlc_status(game_dir: str) -> dict:
    """
    Verifica cada DLC pelos arquivos .ff dos mapas. Retorna um dict com
    a chave da DLC ("1", "2") e o estado:
      "ok"      - todos os mapas encontrados
      "partial" - só alguns mapas encontrados
      "missing" - nenhum mapa encontrado
    """
    files = _zone_files(game_dir)
    status = {}
    for key, dlc in IW4_DLC.items():
        found = sum(1 for m in dlc["maps"] if f"{m}.ff" in files)
        if found == len(dlc["maps"]):
            status[key] = "ok"
        elif found:
            status[key] = "partial"
        else:
            status[key] = "missing"
    return status


# Os arquivos 32-bit podem ir para esta subpasta da instalação do MW2 em
# vez de substituir os da Steam. A instalação da Steam fica intacta, então
# atualizações e "Verificar integridade" nunca estragam a cópia 32-bit.
DOWNGRADE_SUBDIR = "downgrade"


def downgrade_dir(install_dir: str) -> str:
    return os.path.join(install_dir, DOWNGRADE_SUBDIR)


# Detecção: tipo de máquina no cabeçalho PE dos executáveis do jogo.
# 0x014C = x86 (32-bit), 0x8664 = x64 (64-bit).
_IW4_MP_EXE = "iw4mp.exe"
_IW4_SP_EXE = "iw4sp.exe"
_PE_I386  = 0x014C
_PE_AMD64 = 0x8664

# Espaço livre mínimo (GB)
REQUIRED_FREE_SPACE_GB = 15
REQUIRED_FREE_SPACE_DLC_GB = 3  # quando baixa só as DLCs

# Regex para capturar o usuário na saída do DepotDownloader
# (a saída do DepotDownloader é em inglês, por isso o texto em inglês)
_USERNAME_RE = re.compile(
    r"Success!.*-username\s+(\S+)\s+-remember-password"
)

# Caracteres de bloco do QR code
_QR_CHARS = frozenset("█▀▄▐▌░▒▓ ")


# ── Funções auxiliares ───────────────────────────────────────────────────────

def banner():
    width = 58
    lines = [
        f"Downgrader 32-bit do MW2 (2009)  v{VERSION}",
        f"Criado por {AUTHOR}",
        "",
        "DepotDownloader por SteamRE (Licença MIT)",
        "https://github.com/SteamRE/DepotDownloader",
    ]
    print()
    print(f"{C.CYAN}{C.BOLD}╔{'═' * width}╗")
    for i, text in enumerate(lines):
        # As duas primeiras linhas ficam centralizadas, o resto alinhado à esquerda
        body = text.center(width) if i < 2 else ("  " + text).ljust(width)
        print(f"║{body}║")
    print(f"╚{'═' * width}╝{C.RESET}")
    print()


def info(msg):
    print(f"  {C.CYAN}[INFO]{C.RESET}  {msg}")

def ok(msg):
    print(f"  {C.GREEN}[ OK ]{C.RESET}  {msg}")

def warn(msg):
    print(f"  {C.YELLOW}[AVISO]{C.RESET} {msg}")

def fail(msg):
    print(f"  {C.RED}[ERRO]{C.RESET}  {msg}")

def progress(msg):
    print(f"  {C.DIM}  ...  {msg}{C.RESET}")

def ask_yes_no(prompt, default=True):
    hint = "[S/n]" if default else "[s/N]"
    while True:
        resp = input(f"  {C.YELLOW}  ?   {prompt} {hint}:{C.RESET} ").strip().lower()
        if resp == "":
            return default
        if resp in ("s", "sim", "y", "yes"):
            return True
        if resp in ("n", "nao", "não", "no"):
            return False

def press_enter(msg="Pressione Enter para continuar..."):
    input(f"\n  {C.DIM}{msg}{C.RESET}")


def progress_bar(percent: float, width: int = 40, label: str = ""):
    """Desenha uma barra de progresso na linha atual (0.0 a 100.0)."""
    percent = max(0.0, min(100.0, percent))
    filled = int(width * percent / 100.0)
    empty = width - filled
    bar = f"{C.GREEN}{'█' * filled}{C.DIM}{'░' * empty}{C.RESET}"
    line = f"\r  {bar}  {percent:5.1f}%"
    if label:
        line += f"  {C.DIM}{label}{C.RESET}"
    print(f"{line:<100}", end="", flush=True)


def progress_bar_done(msg: str = ""):
    print()
    if msg:
        ok(msg)


# ── Caminho do DepotDownloader ───────────────────────────────────────────────

def get_depot_downloader_path() -> str | None:
    """
    Retorna o caminho do DepotDownloader.exe incluso (sys._MEIPASS num
    pacote PyInstaller --onefile, senão ao lado deste script).
    """
    if getattr(sys, "_MEIPASS", None):
        path = os.path.join(sys._MEIPASS, "DepotDownloader.exe")
    else:
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "DepotDownloader.exe")
    if not os.path.isfile(path):
        fail("DepotDownloader.exe não encontrado.")
        fail(f"Esperado em: {path}")
        fail("Se estiver rodando pelo código, coloque o DepotDownloader.exe ao lado deste script.")
        return None
    return path


# ── Detecção da Steam no Windows ─────────────────────────────────────────────

def find_steam_root() -> str | None:
    """Encontra a pasta da Steam (registro, depois caminho padrão)."""
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam")
        steam_path, _ = winreg.QueryValueEx(key, "SteamPath")
        winreg.CloseKey(key)
        steam_path = os.path.normpath(steam_path)
        if os.path.isdir(steam_path):
            return steam_path
    except OSError:
        pass

    default = os.path.join(
        os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
        "Steam",
    )
    if os.path.isdir(default):
        return default
    return None


def find_library_dirs(steam_root: str) -> list[str]:
    """Lê o libraryfolders.vdf e retorna todas as pastas steamapps."""
    dirs = []
    seen = set()

    def add(path):
        path = os.path.normpath(path)
        if path not in seen and os.path.isdir(path):
            seen.add(path)
            dirs.append(path)

    add(os.path.join(steam_root, "steamapps"))

    vdf_path = os.path.join(steam_root, "steamapps", "libraryfolders.vdf")
    if os.path.isfile(vdf_path):
        try:
            with open(vdf_path, "r", encoding="utf-8", errors="replace") as f:
                content = f.read()
            for path in re.findall(r'"path"\s+"([^"]+)"', content):
                path = path.replace("\\\\", "\\")
                add(os.path.join(path, "steamapps"))
        except Exception:
            pass

    return dirs


def find_mw2_installs(steam_root: str) -> list[dict]:
    """
    Procura as instalações do MW2 em todas as bibliotecas da Steam.
    Principal: arquivos appmanifest ACF. Alternativa: registro do Windows.
    Retorna uma lista de dicts com 'appid', 'label' e 'install_dir'.
    """
    library_dirs = find_library_dirs(steam_root)
    found = []
    seen_dirs = set()

    for appid, label in IW4_APPIDS.items():
        for steamapps_dir in library_dirs:
            acf = os.path.join(steamapps_dir, f"appmanifest_{appid}.acf")
            if not os.path.isfile(acf):
                continue

            install_name = None
            state_flags = None
            try:
                with open(acf, "r", encoding="utf-8", errors="replace") as f:
                    for line in f:
                        m = re.search(r'"installdir"\s+"([^"]+)"', line)
                        if m:
                            install_name = m.group(1)
                        m = re.search(r'"StateFlags"\s+"(\d+)"', line)
                        if m:
                            state_flags = m.group(1)
                        if install_name and state_flags:
                            break
            except Exception:
                continue

            # Bit 4 = totalmente instalado (ex.: 6 = instalado, atualização pendente)
            if not install_name or not (int(state_flags or 0) & 4):
                continue

            install_dir = os.path.join(steamapps_dir, "common", install_name)
            norm = os.path.normpath(install_dir).lower()
            if os.path.isdir(install_dir) and norm not in seen_dirs:
                seen_dirs.add(norm)
                found.append({"appid": appid, "label": label,
                              "install_dir": install_dir})
                break

    if not found:
        found = _find_mw2_installs_registry(seen_dirs)
    return found


def _find_mw2_installs_registry(seen_dirs: set) -> list[dict]:
    """Alternativa: HKLM\\...\\Uninstall\\Steam App XXXXX -> InstallLocation."""
    found = []
    for appid, label in IW4_APPIDS.items():
        key_path = (r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"
                    rf"\Steam App {appid}")
        try:
            key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key_path, 0,
                                 winreg.KEY_READ | winreg.KEY_WOW64_32KEY)
            install_dir, _ = winreg.QueryValueEx(key, "InstallLocation")
            winreg.CloseKey(key)
        except OSError:
            continue
        if not install_dir:
            continue
        install_dir = os.path.normpath(install_dir)
        norm = install_dir.lower()
        if os.path.isdir(install_dir) and norm not in seen_dirs:
            seen_dirs.add(norm)
            found.append({"appid": appid, "label": f"{label} (registro)",
                          "install_dir": install_dir})
    return found


# ── Detecção 32/64-bit ───────────────────────────────────────────────────────

def pe_machine(path: str) -> int | None:
    """
    Retorna o campo 'Machine' do cabeçalho PE de um executável, ou None
    se o arquivo não existir ou não for um PE válido.
    0x014C = x86, 0x8664 = x64.
    """
    try:
        with open(path, "rb") as f:
            if f.read(2) != b"MZ":
                return None
            f.seek(0x3C)
            (pe_offset,) = struct.unpack("<I", f.read(4))
            f.seek(pe_offset)
            if f.read(4) != b"PE\0\0":
                return None
            (machine,) = struct.unpack("<H", f.read(2))
            return machine
    except (OSError, struct.error):
        return None


def describe_bitness(game_dir: str) -> str:
    """Descrição legível da arquitetura do iw4mp.exe em game_dir."""
    machine = pe_machine(os.path.join(game_dir, _IW4_MP_EXE))
    if machine == _PE_I386:
        return "32-bit"
    if machine == _PE_AMD64:
        return "64-bit"
    if machine is None:
        return f"{_IW4_MP_EXE} não encontrado"
    return f"desconhecido (PE machine 0x{machine:04X})"


def needs_base_downgrade(game_dir: str) -> bool:
    """True se o iw4mp.exe em game_dir não existir ou não for x86 (32-bit)."""
    return pe_machine(os.path.join(game_dir, _IW4_MP_EXE)) != _PE_I386


# ── Espaço em disco ──────────────────────────────────────────────────────────

def check_free_space_gb(path: str) -> float:
    try:
        return shutil.disk_usage(path).free / (1024 ** 3)
    except Exception:
        return 0.0


# ── Detecção do QR code ──────────────────────────────────────────────────────

def _is_qr_line(line: str) -> bool:
    """Verifica se a linha faz parte de um QR code (maioria caracteres de bloco)."""
    stripped = line.strip()
    if not stripped:
        return False
    block_count = sum(1 for c in stripped if c in _QR_CHARS)
    return block_count > len(stripped) * 0.5


# ── Download com DepotDownloader e login por QR ──────────────────────────────

def run_depot_download(
    dd_path: str,
    staging_dir: str,
    depot_info: dict,
    username: str | None = None,
) -> tuple[bool, str | None]:
    """
    Roda o DepotDownloader para um depot, com login por QR code.
    Retorna (sucesso, usuário). O usuário é reaproveitado nos próximos
    depots, então o QR code só precisa ser escaneado uma vez. Tenta de
    novo quando o QR expira, mas mostra erros reais (acesso negado, 401,
    manifest inexistente) em vez de confundi-los com QR expirado.

    Obs.: os textos comparados com a saída do DepotDownloader continuam
    em inglês porque o próprio DepotDownloader escreve em inglês.
    """
    os.makedirs(staging_dir, exist_ok=True)
    attempt = 0
    max_qr_retries = 5

    while True:
        attempt += 1
        cmd = [
            dd_path,
            "-app", str(depot_info["app"]),
            "-depot", str(depot_info["depot"]),
            "-manifest", depot_info["manifest"],
            "-dir", staging_dir,
            "-remember-password",
        ]
        if username:
            cmd.extend(["-username", username])
        else:
            cmd.append("-qr")

        if attempt > 1:
            info(f"Tentando o login por QR de novo (tentativa {attempt})...")
        else:
            info(f"Baixando o depot {depot_info['depot']} (app {depot_info['app']})...")

        captured_username = None
        auth_succeeded = False
        error_lines = []
        got_qr_refresh = False
        # O DepotDownloader sai com código 0 mesmo quando o depot "não está
        # disponível para esta conta"; nesse caso ele informa 0 depots.
        nothing_downloaded = False

        try:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
                cwd=os.path.dirname(dd_path),
                encoding="utf-8",
                errors="replace",
            )

            qr_lines = []
            reading_qr = False

            for line in proc.stdout:
                line = line.rstrip("\n\r")

                # Início / atualização do QR code
                if "QR code has changed" in line or "Use the Steam Mobile App" in line:
                    reading_qr = True
                    got_qr_refresh = True
                    qr_lines = []
                    print()
                    info("Escaneie este QR code com o app Steam no celular:")
                    print()
                    continue

                # Conteúdo do QR code
                if reading_qr:
                    if _is_qr_line(line):
                        qr_lines.append(line)
                        print(f"    {line}")
                        continue
                    elif qr_lines:
                        print()
                        info("Aguardando a autenticação...")
                        qr_lines = []
                        reading_qr = False

                # Login bem-sucedido
                m = _USERNAME_RE.search(line)
                if m:
                    captured_username = m.group(1)
                    auth_succeeded = True
                    ok(f"Autenticado como: {captured_username}")
                    continue

                # Progresso
                if "Got depot key" in line:
                    progress(f"Baixando o depot {depot_info['depot']}...")
                elif "%" in line:
                    pct_match = re.search(r"([\d.]+)\s*%", line)
                    if pct_match:
                        progress_bar(float(pct_match.group(1)),
                                     label=f"Depot {depot_info['depot']}")
                elif "Total downloaded" in line or "already" in line.lower():
                    if "from 0 depots" in line:
                        nothing_downloaded = True
                        print()
                    else:
                        progress_bar_done(line.strip())
                else:
                    # Guarda linhas que podem ser mensagens de erro do
                    # DepotDownloader para mostrar depois.
                    stripped = line.strip()
                    if stripped and not _is_qr_line(line):
                        error_lines.append(stripped)

            proc.wait()

            if (proc.returncode == 0 and (auth_succeeded or username)
                    and not nothing_downloaded):
                progress_bar(100.0, label=f"Depot {depot_info['depot']}")
                progress_bar_done(f"Download do depot {depot_info['depot']} concluído.")
                return True, captured_username or username

            # Logou, mas esta conta não tem acesso ao depot
            if nothing_downloaded:
                fail(f"O depot {depot_info['depot']} não está disponível para esta conta Steam.")
                return False, captured_username or username

            # Login salvo falhou
            if username:
                fail(f"O DepotDownloader terminou com o código {proc.returncode}")
                if error_lines:
                    fail("Saída do DepotDownloader:")
                    for el in error_lines[-10:]:
                        print(f"         {C.DIM}{el}{C.RESET}")
                return False, username

            # Erro real depois do login (401, acesso negado, manifest
            # inexistente): não adianta tentar o QR de novo.
            _error_keywords = (
                "401", "access denied", "aborting",
                "result: 0", "no manifest request code",
                "unable to download", "not completely downloaded",
                "not available", "could not get depot key",
            )
            real_error = any(
                any(kw in el.lower() for kw in _error_keywords)
                for el in error_lines
            )

            if real_error or (auth_succeeded and proc.returncode != 0):
                fail(f"O DepotDownloader falhou (código {proc.returncode}).")
                if error_lines:
                    fail("Saída do DepotDownloader:")
                    for el in error_lines[-10:]:
                        print(f"         {C.DIM}{el}{C.RESET}")
                if auth_succeeded:
                    fail("O login funcionou, mas o download foi negado.")
                    fail("Confira se a sua conta Steam tem o Call of Duty:")
                    fail("Modern Warfare 2 (appid 10180) e o Multiplayer (10190).")
                    fail("Se for uma DLC, a conta precisa ter comprado essa DLC.")
                return False, captured_username

            # Nenhum QR apareceu: o DepotDownloader falhou por outro motivo
            if not got_qr_refresh:
                fail(f"O DepotDownloader falhou (código {proc.returncode}).")
                for el in error_lines[-10:]:
                    print(f"         {C.DIM}{el}{C.RESET}")
                return False, None

            # QR realmente expirou: sem login, sem erro real, QR foi mostrado
            if attempt >= max_qr_retries:
                fail(f"O login por QR falhou depois de {max_qr_retries} tentativas.")
                return False, None

            warn("O QR code expirou. Gerando um novo...")

        except FileNotFoundError:
            fail("DepotDownloader.exe não encontrado ou não pôde ser executado.")
            return False, username
        except Exception as ex:
            fail(f"Erro no DepotDownloader: {ex}")
            return False, username


# ── Junção dos arquivos ──────────────────────────────────────────────────────

def merge_depots(staging_dir: str, depot_dirs: list[str], target: str) -> bool:
    """Junta cada pasta de depot baixada (em ordem) na pasta de destino."""
    info(f"Copiando os arquivos baixados para {target}...")
    os.makedirs(target, exist_ok=True)
    for depot_dir in depot_dirs:
        _merge_tree(depot_dir, target)
    ok("Arquivos copiados.")

    _cleanup_dd_artifacts(target)

    info("Limpando os arquivos temporários...")
    shutil.rmtree(staging_dir, ignore_errors=True)
    ok("Arquivos temporários removidos.")
    return True


def _cleanup_dd_artifacts(install_dir: str):
    """Remove da pasta do jogo os arquivos de controle do DepotDownloader."""
    shutil.rmtree(os.path.join(install_dir, ".DepotDownloader"), ignore_errors=True)
    try:
        for fname in os.listdir(install_dir):
            if fname.endswith(".manifest"):
                os.remove(os.path.join(install_dir, fname))
    except Exception:
        pass


def _is_dd_artifact(rel_path: str) -> bool:
    parts = rel_path.replace("\\", "/").split("/")
    return parts[0] == ".DepotDownloader" or rel_path.endswith(".manifest")


def _merge_tree(src: str, dst: str):
    """Apaga os arquivos antigos e depois move todos os arquivos de src para dst."""
    rel_files = []
    for dirpath, _, filenames in os.walk(src):
        rel = os.path.relpath(dirpath, src)
        for fname in filenames:
            rf = fname if rel == "." else os.path.join(rel, fname)
            if not _is_dd_artifact(rf):
                rel_files.append(rf)

    total = len(rel_files)
    if total == 0:
        warn("Nenhum arquivo para copiar.")
        return

    # Fase 1: apagar as versões antigas
    deleted = 0
    for i, rf in enumerate(rel_files, 1):
        dst_file = os.path.join(dst, rf)
        if os.path.isfile(dst_file):
            try:
                os.remove(dst_file)
                deleted += 1
            except OSError:
                pass
        if i % 10 == 0 or i == total:
            progress_bar(i / total * 100.0, label="Removendo arquivos antigos")
    progress_bar_done(f"{deleted} arquivos antigos removidos.")

    # Fase 2: mover os arquivos novos para o lugar
    for i, rf in enumerate(rel_files, 1):
        src_file = os.path.join(src, rf)
        dst_file = os.path.join(dst, rf)
        os.makedirs(os.path.dirname(dst_file), exist_ok=True)
        shutil.move(src_file, dst_file)
        if i % 10 == 0 or i == total:
            progress_bar(i / total * 100.0, label="Movendo arquivos")
    progress_bar_done(f"{total} arquivos movidos para o lugar.")


# ── Fluxo principal ──────────────────────────────────────────────────────────

def main():
    os.system("chcp 65001 >nul 2>&1")  # console em UTF-8 para o QR code
    banner()

    info("Procurando a instalação da Steam...")
    steam_root = find_steam_root()
    if not steam_root:
        fail("Instalação da Steam não encontrada.")
        press_enter("Pressione Enter para sair...")
        return 1
    ok(f"Steam encontrada: {steam_root}")

    info("Procurando o Call of Duty: Modern Warfare 2 (2009)...")
    installs = find_mw2_installs(steam_root)

    if not installs:
        fail("MW2 não encontrado em nenhuma biblioteca da Steam.")
        fail("Confira se o MW2 (10180) ou o MW2 Multiplayer (10190) está instalado.")
        print()
        if ask_yes_no("Digitar o caminho da instalação do MW2 manualmente?", default=False):
            manual = os.path.normpath(input("  Caminho: ").strip().strip('"'))
            if not os.path.isdir(manual):
                fail(f"Pasta não encontrada: {manual}")
                press_enter("Pressione Enter para sair...")
                return 1
            installs = [{"appid": "manual", "label": "Manual", "install_dir": manual}]
        else:
            press_enter("Pressione Enter para sair...")
            return 1

    if len(installs) == 1:
        inst = installs[0]
    else:
        print()
        info("Mais de uma instalação do MW2 encontrada:")
        print()
        for i, it in enumerate(installs, 1):
            print(f"    {C.CYAN}{i}{C.RESET}  {it['label']} (appid {it['appid']})")
            print(f"       {C.DIM}{it['install_dir']}{C.RESET}")
            print()
        valid = [str(i) for i in range(1, len(installs) + 1)]
        while True:
            pick = input(f"  {C.YELLOW}  ?   Escolha a instalação ({'/'.join(valid)}):{C.RESET} ").strip()
            if pick in valid:
                break
        inst = installs[int(pick) - 1]

    ok(f"{inst['label']} encontrado: {inst['install_dir']}")
    success = downgrade_install(inst["install_dir"])
    press_enter("Pressione Enter para sair...")
    return 0 if success else 1


def downgrade_install(install_dir: str) -> bool:
    """
    Fluxo completo de downgrade para uma instalação do MW2:
      1. Escolhe a pasta de destino (subpasta downgrade/, outra pasta
         qualquer ou a própria instalação da Steam).
      2. Verifica se o jogo base já é 32-bit (com opção de reparo).
      3. Verifica quais DLCs faltam e pergunta se quer baixar.
      4. Baixa os depots, junta os arquivos e confere o resultado.
    """
    info("Verificando a versão do MW2...")
    info(f"Instalação da Steam: {describe_bitness(install_dir)}")
    if needs_base_downgrade(install_dir):
        warn("O MW2 da Steam não é 32-bit. É preciso fazer o downgrade para clients 32-bit (IW4x).")

    target = ask_target_dir(install_dir)
    if not target:
        return False
    info(f"Pasta de destino: {describe_bitness(target)}")

    # ── Jogo base ────────────────────────────────────────────────
    base_needed = needs_base_downgrade(target)
    if not base_needed:
        print()
        ok("O MW2 já é 32-bit. Não precisa de downgrade.")
        base_needed = ask_yes_no("Baixar os arquivos 32-bit de novo mesmo assim (reparo)?",
                                 default=False)

    # ── DLCs ─────────────────────────────────────────────────────
    print()
    info("Verificando as DLCs...")
    dlc_keys = []
    for key, st in detect_dlc_status(target).items():
        name = IW4_DLC[key]["name"]
        if st == "ok":
            ok(f"{name}: instalada")
        elif st == "partial":
            warn(f"{name}: incompleta (faltam mapas)")
            dlc_keys.append(key)
        else:
            warn(f"{name}: não encontrada")
            dlc_keys.append(key)

    if dlc_keys:
        names = ", ".join(IW4_DLC[k]["name"] for k in dlc_keys)
        print()
        info(f"DLCs para baixar: {names}")
        info("Cada DLC precisa ter sido comprada na Steam. As que a sua conta")
        info("não tiver vão falhar no download (isso é normal) e serão puladas.")
        if not ask_yes_no("Baixar as DLCs que faltam?", default=True):
            dlc_keys = []
            ok("Pulando as DLCs.")
    else:
        ok("Todas as DLCs estão instaladas.")

    if not base_needed and not dlc_keys:
        print_client_hint(target)
        return True

    # ── Preparação ───────────────────────────────────────────────
    # Mede o espaço no disco de destino (pode ser outro disco na opção 2)
    need_gb = REQUIRED_FREE_SPACE_GB if base_needed else REQUIRED_FREE_SPACE_DLC_GB
    free_gb = check_free_space_gb(_existing_parent(target))
    info(f"Espaço livre em disco: {free_gb:.1f} GB (precisa de {need_gb} GB)")
    if free_gb < need_gb:
        fail(f"Espaço em disco insuficiente. Precisa de pelo menos {need_gb} GB.")
        return False
    ok("Espaço em disco suficiente.")

    dd_path = get_depot_downloader_path()
    if not dd_path:
        return False
    ok(f"DepotDownloader pronto: {os.path.basename(dd_path)}")

    depot_plan = []
    if base_needed:
        depot_plan += [dict(d) for d in IW4_DEPOTS]
    for key in dlc_keys:
        dlc = IW4_DLC[key]
        depot_plan.append({"app": dlc["app"], "depot": dlc["depot"],
                           "manifest": dlc["manifest"], "dlc": key})

    parts = []
    if base_needed:
        parts.append(f"{len(IW4_DEPOTS)} do jogo base")
    if dlc_keys:
        parts.append(f"{len(dlc_keys)} de DLC")
    info(f"Depots para baixar: {len(depot_plan)} ({', '.join(parts)})")

    # Pasta temporária ao lado do destino, no mesmo disco, para que mover
    # os arquivos seja instantâneo (só renomeia, sem copiar).
    staging_dir = os.path.join(os.path.dirname(os.path.abspath(target)),
                               "_mw2_downgrade_staging")

    print()
    info("Você precisa entrar com a sua conta Steam.")
    info("Vai aparecer um QR code. Escaneie com o app Steam no celular.")
    info("(O login só é usado para baixar os arquivos dos depots do MW2.)")
    press_enter()

    # ── Download ─────────────────────────────────────────────────
    # Cada depot tem a sua subpasta temporária, assim uma DLC que falhar
    # pode ser descartada sem mexer nas outras.
    shutil.rmtree(staging_dir, ignore_errors=True)  # sobra de uma execução anterior
    username = None
    depot_dirs = []
    installed_dlc = []
    for i, depot_info in enumerate(depot_plan, 1):
        print()
        dlc_key = depot_info.get("dlc")
        label = f" ({IW4_DLC[dlc_key]['name']})" if dlc_key else ""
        info(f"Depot {i} de {len(depot_plan)}: {depot_info['depot']}{label}")
        depot_dir = os.path.join(staging_dir, str(depot_info["depot"]))
        success, username = run_depot_download(dd_path, depot_dir, depot_info,
                                               username=username)
        if not success:
            fail(f"Falha ao baixar o depot {depot_info['depot']}.")
            if dlc_key:
                # DLC não comprada é normal: descarta e segue
                warn(f"Pulando {IW4_DLC[dlc_key]['name']}. A sua conta Steam pode não ter essa DLC.")
                shutil.rmtree(depot_dir, ignore_errors=True)
                continue
            # Depot do jogo base falhou: nada aproveitável
            shutil.rmtree(staging_dir, ignore_errors=True)
            return False
        depot_dirs.append(depot_dir)
        if dlc_key:
            installed_dlc.append(dlc_key)

    if not depot_dirs:
        # Só acontece quando era só DLC e nenhuma pôde ser baixada
        shutil.rmtree(staging_dir, ignore_errors=True)
        warn("Nenhuma das DLCs pôde ser baixada (a conta não tem nenhuma delas).")
        print_client_hint(target)
        return True

    # ── Junção e conferência ─────────────────────────────────────
    print()
    merge_depots(staging_dir, depot_dirs, target)

    if base_needed and needs_base_downgrade(target):
        warn("Os arquivos foram copiados, mas o MW2 ainda não parece ser 32-bit.")
        warn(f"{_IW4_MP_EXE}: {describe_bitness(target)}")
        if not _same_dir(target, install_dir):
            warn(f"Apague a pasta {target} e rode esta ferramenta de novo.")
        else:
            warn("Verifique os arquivos do MW2 na Steam e rode esta ferramenta de novo.")
        return False

    # Confere se os mapas das DLCs baixadas apareceram
    status_after = detect_dlc_status(target)
    for key in installed_dlc:
        if status_after[key] != "ok":
            warn(f"{IW4_DLC[key]['name']} foi baixada, mas nem todos os mapas esperados")
            warn("foram encontrados na pasta zone. Confira se os mapas aparecem no jogo.")

    print()
    print(f"  {C.GREEN}{C.BOLD}{'=' * 54}{C.RESET}")
    if base_needed:
        print(f"  {C.GREEN}{C.BOLD}  Downgrade do MW2 para 32-bit concluído!{C.RESET}")
    if installed_dlc:
        names = ", ".join(IW4_DLC[k]["name"] for k in installed_dlc)
        print(f"  {C.GREEN}{C.BOLD}  DLCs instaladas: {names}{C.RESET}")
    print(f"  {C.GREEN}{C.BOLD}{'=' * 54}{C.RESET}")
    print_client_hint(target)
    return True


def _same_dir(a: str, b: str) -> bool:
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def _pick_folder_dialog() -> str | None:
    """Abre a janela do Windows para escolher uma pasta. Retorna None se cancelar."""
    try:
        import tkinter
        from tkinter import filedialog
        root = tkinter.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        path = filedialog.askdirectory(title="Escolha onde salvar o MW2 32-bit")
        root.destroy()
        return os.path.normpath(path) if path else None
    except Exception:
        return None


def ask_custom_dir(install_dir: str) -> str | None:
    """
    Pergunta uma pasta qualquer para salvar o jogo 32-bit.
    Aceita o caminho digitado ou, se ficar vazio, abre a janela de seleção.
    """
    print()
    info("Digite o caminho da pasta onde o MW2 32-bit vai ficar")
    info("(ex.: D:\\Jogos\\MW2). Deixe vazio para abrir a janela de seleção.")
    while True:
        raw = input(f"  {C.YELLOW}  ?   Pasta:{C.RESET} ").strip().strip('"')
        if raw:
            path = os.path.normpath(os.path.abspath(raw))
        else:
            path = _pick_folder_dialog()
            if not path:
                warn("Nenhuma pasta escolhida.")
                if not ask_yes_no("Tentar de novo?", default=True):
                    return None
                continue
            ok(f"Pasta escolhida: {path}")

        if _same_dir(path, install_dir):
            warn("Essa é a própria pasta da Steam. Use a opção de substituir os arquivos")
            warn("da Steam se for isso que você quer.")
            continue

        if os.path.isfile(path):
            fail("Esse caminho é um arquivo, não uma pasta.")
            continue

        if os.path.isdir(path):
            try:
                has_files = any(os.scandir(path))
            except OSError as ex:
                fail(f"Não foi possível abrir a pasta: {ex}")
                continue
            if has_files and not os.path.isfile(os.path.join(path, _IW4_MP_EXE)):
                warn("Essa pasta já tem arquivos e não parece ser do MW2.")
                warn("Arquivos com o mesmo nome dos do jogo serão substituídos.")
                if not ask_yes_no("Usar essa pasta mesmo assim?", default=False):
                    continue
        else:
            if not ask_yes_no(f"A pasta {path} não existe. Criar?", default=True):
                continue
            try:
                os.makedirs(path)
            except OSError as ex:
                fail(f"Não foi possível criar a pasta: {ex}")
                continue
        return path


def ask_target_dir(install_dir: str) -> str | None:
    """
    Pergunta onde salvar os arquivos 32-bit:
      1. pasta 'downgrade' dentro da instalação da Steam (recomendado)
      2. outra pasta qualquer, escolhida pelo usuário
      3. por cima dos arquivos da própria instalação da Steam
    """
    dg_dir = downgrade_dir(install_dir)
    dg_note = " (já existe)" if os.path.isdir(dg_dir) else ""

    print()
    info("Onde você quer salvar o MW2 32-bit?")
    info("As atualizações da Steam e o 'Verificar integridade dos arquivos'")
    info("substituem os arquivos 32-bit. As opções 1 e 2 deixam a instalação")
    info("da Steam intacta, então as atualizações não estragam nada.")
    print()
    print(f"    {C.CYAN}1{C.RESET}  Pasta 'downgrade' dentro da instalação da Steam (recomendado){dg_note}")
    print(f"       {C.DIM}{dg_dir}{C.RESET}")
    print(f"    {C.CYAN}2{C.RESET}  Outra pasta (você escolhe, pode ser em outro disco)")
    print(f"    {C.CYAN}3{C.RESET}  Substituir os arquivos da própria instalação da Steam")
    print(f"       {C.DIM}{install_dir}{C.RESET}")
    print()

    while True:
        pick = input(f"  {C.YELLOW}  ?   Opção [1]:{C.RESET} ").strip() or "1"
        if pick == "1":
            ok(f"Os arquivos 32-bit vão para: {dg_dir}")
            return dg_dir
        if pick == "2":
            path = ask_custom_dir(install_dir)
            if path:
                ok(f"Os arquivos 32-bit vão para: {path}")
            return path
        if pick == "3":
            ok("Os arquivos 32-bit vão substituir os da instalação da Steam.")
            return install_dir


def _existing_parent(path: str) -> str:
    """Primeira pasta existente subindo a partir de path (para medir o espaço livre)."""
    path = os.path.abspath(path)
    while not os.path.isdir(path):
        parent = os.path.dirname(path)
        if parent == path:
            break
        path = parent
    return path


def print_client_hint(game_dir: str):
    print()
    info("Instale ou aponte o seu client 32-bit (ex.: IW4x) para esta pasta:")
    info(f"  {os.path.normpath(game_dir)}")
    info("Abra o jogo a partir dessa pasta, não pela Steam.")


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print(f"\n\n  {C.YELLOW}Cancelado pelo usuário.{C.RESET}")
        sys.exit(1)
    except Exception as ex:
        print(f"\n  {C.RED}Erro inesperado: {ex}{C.RESET}")
        import traceback
        traceback.print_exc()
        input("\n  Pressione Enter para sair...")
        sys.exit(1)
