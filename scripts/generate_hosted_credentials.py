#!/usr/bin/env python3
"""
VECTRA - Hosted Demo Credentials Generator
Generates cryptographically secure, distinct, disposable credentials for hosted deployment.

Usage:
    python scripts/generate_hosted_credentials.py
"""

import secrets
import string
import sys


def generate_secure_password(length: int = 24) -> string:
    """Generate a cryptographically secure password with no whitespace."""
    alphabet = string.ascii_letters + string.digits + "!@#$%&*_-+="
    while True:
        password = "".join(secrets.choice(alphabet) for _ in range(length))
        # Ensure balanced entropy
        has_upper = any(c.isupper() for c in password)
        has_lower = any(c.islower() for c in password)
        has_digit = any(c.isdigit() for c in password)
        has_special = any(c in "!@#$%&*_-+=" for c in password)
        if has_upper and has_lower and has_digit and has_special and " " not in password:
            return password


def main():
    admin_pass = generate_secure_password()
    auditor_pass = generate_secure_password()
    tech_pass = generate_secure_password()

    # Ensure all are mutually distinct
    passwords = {admin_pass, auditor_pass, tech_pass}
    if len(passwords) < 3:
        print("Error: Generated collision, re-run.", file=sys.stderr)
        sys.exit(1)

    print("==================================================================")
    print("VECTRA - Hosted Assessment Demo Credentials")
    print("Keep these credentials secure for assessment submission & Render setup.")
    print("==================================================================")
    print()
    print("--- Render Environment Variables Format ---")
    print("EVAL_ADMIN_USERNAME=demo_admin")
    print(f"EVAL_ADMIN_PASSWORD={admin_pass}")
    print("EVAL_AUDITOR_USERNAME=demo_auditor")
    print(f"EVAL_AUDITOR_PASSWORD={auditor_pass}")
    print("EVAL_TECHNICIAN_USERNAME=demo_technician")
    print(f"EVAL_TECHNICIAN_PASSWORD={tech_pass}")
    print()
    print("--- Assessment Submission Reference Table ---")
    print(f"| Administrator | demo_admin      | {admin_pass} |")
    print(f"| Auditor       | demo_auditor    | {auditor_pass} |")
    print(f"| Technician    | demo_technician | {tech_pass} |")
    print("==================================================================")


if __name__ == "__main__":
    main()
