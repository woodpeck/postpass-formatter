# simple WSGI adapter script to pull in formatter into mod_wsgi
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from formatter import app as application
