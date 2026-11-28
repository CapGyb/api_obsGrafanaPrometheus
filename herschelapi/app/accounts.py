import argparse
import getpass

import psycopg

from .auth import password_hasher


def main():
    parser = argparse.ArgumentParser(description="Cadastra uma conta para o protótipo integrado.")
    parser.add_argument("--nome", required=True)
    parser.add_argument("--email", required=True)
    args = parser.parse_args()
    nome, email = args.nome.strip(), args.email.strip()
    if not 2 <= len(nome) <= 120 or not 3 <= len(email) <= 254 or "@" not in email:
        parser.error("Nome ou e-mail inválido.")
    senha = getpass.getpass("Senha da conta: ")
    if not 8 <= len(senha) <= 256 or senha != getpass.getpass("Confirme a senha: "):
        parser.error("As senhas devem coincidir e ter de 8 a 256 caracteres.")
    try:
        with psycopg.connect(connect_timeout=3) as conn:
            conn.execute("INSERT INTO usuario (nome, email, senha_hash) VALUES (%s, %s, %s)",
                         (nome, email, password_hasher.hash(senha)))
    except psycopg.errors.UniqueViolation:
        raise SystemExit("Já existe uma conta com este e-mail.") from None
    except psycopg.Error:
        raise SystemExit("Falha ao cadastrar a conta no PostgreSQL.") from None
    print("Conta cadastrada.")


if __name__ == "__main__":
    main()
