# scripts/create_admin.py
"""
첫 관리자 계정을 만든다. 관리자가 비밀번호를 잊었을 때도 쓴다.

    python scripts/create_admin.py

비밀번호는 입력해도 화면에 보이지 않는다.
"""
import getpass
import sys
from pathlib import Path

from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from utils.accounts import AccountError, AccountStore, check_new_password, clean_login, clean_name  # noqa: E402


def ask(question, check, read=input):
    """맞게 쓸 때까지 다시 묻는다"""
    while True:
        value = read(question)
        try:
            check(value)
            return value
        except AccountError as e:
            print(f"  {e}")


def main():
    load_dotenv()
    accounts = AccountStore()
    login = clean_login(ask("관리자 아이디: ", clean_login))
    if accounts.exists(login) and input("이미 있는 아이디입니다. 비밀번호를 새로 정하고 관리자로 만들까요? (y/n) ").strip().lower() != "y":
        return
    name = ask("이름: ", clean_name)
    password = ask("비밀번호 (15자 이상, 화면에 보이지 않음): ", lambda p: check_new_password(login, p), getpass.getpass)
    if getpass.getpass("한 번 더: ") != password:
        print("두 비밀번호가 다릅니다. 다시 실행해 주세요.")
        return
    accounts.save_admin(login, name, password)
    print(f"관리자 계정 '{login}'을 저장했습니다. 이제 화면에서 로그인할 수 있습니다.")


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        print("\n그만두었습니다. 저장하지 않았습니다.")
