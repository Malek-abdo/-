import requests
import os

url = "https://everyayah.com/data/Alafasy_128kbps/009020.mp3"
path = r"f:\app\برنامج القران الكريم\audio\test.mp3"

try:
    print(f"Downloading from {url}...")
    r = requests.get(url, timeout=10)
    print(f"Status Code: {r.status_code}")
    if r.status_code == 200:
        with open(path, 'wb') as f:
            f.write(r.content)
        print(f"Success! File size: {os.path.getsize(path)}")
    else:
        print(f"Failed to download: {r.status_code}")
except Exception as e:
    print(f"Error: {e}")
