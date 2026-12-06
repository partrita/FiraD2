import json
import os
import shutil
import sys
import tempfile
import urllib.error
import urllib.request
import zipfile

from config import (
    BUILT_FONTS_PATH,
    D2CODING_LATEST_RELEASE_API,
    EN_FONT_PATH,
    KO_FONT_PATH,
    EN_NERD_FONT_PATH,
)


def print_usage():
    """사용법 안내 메시지를 출력합니다."""
    print(f"python {sys.argv[0]} <subcommand>\n")
    print("subcommand:")
    print("    download : naver/d2-coding-font 최신 릴리즈에서 D2Coding 폰트를 다운로드합니다.")
    print("    build    : assets 디렉터리의 폰트를 병합하고 출력합니다.")
    print("    test     : 폰트 빌드 프로세스를 테스트합니다.")
    print("    clean    : 출력 파일을 삭제합니다.")




def check_font_directories():
    """필요한 폰트 디렉터리들이 존재하는지 확인합니다."""
    directories = {
        "영문 폰트": EN_FONT_PATH,
        "한글 폰트": KO_FONT_PATH,
        "너드 폰트": EN_NERD_FONT_PATH
    }
    
    missing_dirs = []
    for name, path in directories.items():
        if not os.path.exists(path):
            missing_dirs.append((name, path))
        else:
            ttf_files = [f for f in os.listdir(path) if f.lower().endswith('.ttf')]
            if not ttf_files:
                print(f"[WARNING] {name} 디렉터리({path})에 TTF 파일이 없습니다.")
            else:
                print(f"[INFO] {name} 디렉터리 확인: {len(ttf_files)}개 폰트 파일 발견")
    
    if missing_dirs:
        print("[ERROR] 다음 디렉터리들이 누락되었습니다:")
        for name, path in missing_dirs:
            print(f"  - {name}: {path}")
        return False
    
    return True


def test_font_build():
    """폰트 빌드 프로세스를 테스트합니다."""
    print("[INFO] 폰트 빌드 테스트 시작")
    
    if not check_font_directories():
        print("[ERROR] 필요한 폰트 디렉터리가 누락되었습니다.")
        return False
    
    try:
        # FontForge 모듈 임포트 테스트
        import fontforge
        print("[INFO] FontForge 모듈 로드 성공")
        
        # 각 디렉터리에서 첫 번째 폰트 파일 로드 테스트
        test_dirs = [EN_FONT_PATH, KO_FONT_PATH, EN_NERD_FONT_PATH]
        for test_dir in test_dirs:
            ttf_files = [f for f in os.listdir(test_dir) if f.lower().endswith('.ttf')]
            if ttf_files:
                test_file = os.path.join(test_dir, ttf_files[0])
                try:
                    font = fontforge.open(test_file)
                    print(f"[INFO] 폰트 로드 테스트 성공: {ttf_files[0]} (Family: {font.familyname})")
                    font.close()
                except Exception as e:
                    print(f"[ERROR] 폰트 로드 테스트 실패 ({ttf_files[0]}): {e}")
                    return False
        
        print("[INFO] 모든 테스트가 성공했습니다. 폰트 빌드를 진행할 수 있습니다.")
        return True
        
    except ImportError as e:
        print(f"[ERROR] FontForge 모듈을 찾을 수 없습니다: {e}")
        print("[INFO] FontForge 설치: pip install fontforge-python 또는 시스템 패키지 관리자 사용")
        return False
    except Exception as e:
        print(f"[ERROR] 테스트 중 오류 발생: {e}")
        return False


def clean():
    """출력 파일을 삭제합니다."""
    print("[INFO] 출력 파일 삭제 중")
    if os.path.exists(BUILT_FONTS_PATH):
        shutil.rmtree(BUILT_FONTS_PATH)
        print(f"[INFO] {BUILT_FONTS_PATH} 디렉터리를 삭제했습니다.")
    else:
        print(f'[INFO] "{BUILT_FONTS_PATH}" 디렉터리를 찾을 수 없어 건너뜁니다.')




def _build_github_headers() -> dict:
    """GitHub API 요청에 사용할 HTTP 헤더를 생성합니다."""
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "FiraD2-Build",
    }
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _select_d2coding_asset(release_data: dict) -> tuple:
    """릴리즈 메타데이터에서 D2Coding ZIP 에셋 이름과 다운로드 URL을 선택합니다."""
    zip_assets = [
        asset
        for asset in release_data.get("assets", [])
        if asset.get("name", "").lower().endswith(".zip")
        and asset.get("browser_download_url")
    ]
    if not zip_assets:
        raise RuntimeError("최신 릴리즈에서 ZIP 에셋을 찾을 수 없습니다.")

    for asset in zip_assets:
        if asset["name"].lower().startswith("d2coding"):
            return asset["name"], asset["browser_download_url"]

    first = zip_assets[0]
    return first["name"], first["browser_download_url"]


def _extract_d2coding_ttfs(zip_path: str, dest_dir: str) -> list:
    """D2Coding ZIP 아카이브에서 표준 TTF 폰트를 추출하고 기존 TTF를 교체합니다."""
    with zipfile.ZipFile(zip_path, "r") as zf:
        entries = [
            info
            for info in zf.infolist()
            if not info.is_dir() and info.filename.lower().endswith(".ttf")
        ]

        # 기본 D2Coding/ 디렉터리 내 TTF를 우선 선택 (Ligature/All 변형 제외)
        selected = [
            info
            for info in entries
            if info.filename.replace("\\", "/").startswith("D2Coding/")
        ]

        if not selected:
            selected = [
                info
                for info in entries
                if "ligature" not in info.filename.lower()
                and any(
                    weight in os.path.basename(info.filename).lower()
                    for weight in ("regular", "bold")
                )
            ]

        if not selected:
            raise RuntimeError("ZIP 아카이브에서 D2Coding TTF 파일을 찾을 수 없습니다.")

        os.makedirs(dest_dir, exist_ok=True)
        for existing in os.listdir(dest_dir):
            if existing.lower().endswith(".ttf"):
                os.remove(os.path.join(dest_dir, existing))

        extracted_files = []
        for info in selected:
            filename = os.path.basename(info.filename)
            if not filename:
                continue
            target_path = os.path.join(dest_dir, filename)
            with zf.open(info) as src, open(target_path, "wb") as dst:
                shutil.copyfileobj(src, dst)
            extracted_files.append(filename)

        return extracted_files


def download_d2coding() -> bool:
    """naver/d2-coding-font 최신 릴리즈에서 D2Coding 폰트를 다운로드합니다."""
    print(f"[INFO] 최신 D2Coding 릴리즈 조회 중: {D2CODING_LATEST_RELEASE_API}")
    req = urllib.request.Request(
        D2CODING_LATEST_RELEASE_API, headers=_build_github_headers()
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            release_data = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, json.JSONDecodeError) as e:
        print(f"[ERROR] 최신 릴리즈 정보를 가져오지 못했습니다: {e}")
        return False

    tag_name = release_data.get("tag_name", "unknown")
    try:
        asset_name, download_url = _select_d2coding_asset(release_data)
    except RuntimeError as e:
        print(f"[ERROR] {e}")
        return False

    print(f"[INFO] 릴리즈 {tag_name}에서 {asset_name} 다운로드 중...")
    try:
        with tempfile.TemporaryDirectory() as tmpdir:
            zip_path = os.path.join(tmpdir, asset_name)
            dl_req = urllib.request.Request(
                download_url, headers={"User-Agent": "FiraD2-Build"}
            )
            with urllib.request.urlopen(dl_req, timeout=120) as resp, open(
                zip_path, "wb"
            ) as out:
                shutil.copyfileobj(resp, out)

            extracted = _extract_d2coding_ttfs(zip_path, KO_FONT_PATH)
    except (urllib.error.URLError, zipfile.BadZipFile, RuntimeError, OSError) as e:
        print(f"[ERROR] D2Coding 폰트 다운로드/압축 해제 실패: {e}")
        return False

    print(f"[INFO] {KO_FONT_PATH}에 {len(extracted)}개 폰트 파일을 업데이트했습니다:")
    for name in extracted:
        print(f"  - {name}")
    return True


def main():
    if len(sys.argv) == 1:
        print_usage()
        exit(1)

    subcommand = sys.argv[1]

    if subcommand == "download":
        if not download_d2coding():
            exit(1)
    elif subcommand == "build":
        from hangulify import build_fonts

        print("[INFO] 폰트 디렉터리 확인 중")
        if check_font_directories():
            print("[INFO] 폰트 빌드 시작")
            build_fonts()
        else:
            print("[ERROR] 폰트 빌드에 필요한 파일이 준비되지 않았습니다.")
            exit(1)
    elif subcommand == "test":
        success = test_font_build()
        if not success:
            exit(1)
    elif subcommand == "clean":
        clean()
    else:
        print_usage()
        exit(1)


if __name__ == "__main__":
    main()
