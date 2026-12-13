"""Vercel build step. Vercel runs collectstatic itself; this only handles migrations.

Only production deployments migrate, so a preview of an unmerged branch never changes
the live database.
"""
import os
import subprocess
import sys


def main():
    if os.environ.get('VERCEL_ENV') != 'production':
        print('Not a production deployment: skipping migrations.')
        return
    subprocess.run([sys.executable, 'manage.py', 'migrate', '--noinput'], check=True)


if __name__ == '__main__':
    main()
