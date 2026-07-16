import os
import subprocess
import sys

root = r'C:\Users\T Shivasri\OneDrive\Desktop\Lead Qualification & Outreach Agent\backend'
os.chdir(root)
proc = subprocess.run([r'C:\Users\T Shivasri\AppData\Local\Programs\Python\Python311\python.exe', '-m', 'pytest', 'tests/test_email_draft_agent.py', '-x'], check=False)
sys.exit(proc.returncode)
