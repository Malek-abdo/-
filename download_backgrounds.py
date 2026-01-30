import requests
import os

# Pexels API Configuration
API_KEY = "vArH1bZzFqOjjexKTT5edmr23WxVJcAkGt0awzOvX20IAvScG9pINZeZ"
HEADERS = {"Authorization": API_KEY}

# Directory to save videos
VIDEO_DIR = os.path.join(os.path.dirname(__file__), "video")
os.makedirs(VIDEO_DIR, exist_ok=True)

def search_videos(query, orientation="portrait", per_page=10):
    """Search for videos on Pexels"""
    url = "https://api.pexels.com/videos/search"
    params = {
        "query": query,
        "orientation": orientation,
        "per_page": per_page,
        "size": "medium"
    }
    
    response = requests.get(url, headers=HEADERS, params=params)
    if response.status_code == 200:
        return response.json()
    else:
        print(f"Error: {response.status_code}")
        return None

def download_video(url, filename):
    """Download a video from URL"""
    filepath = os.path.join(VIDEO_DIR, filename)
    
    # Skip if already exists
    if os.path.exists(filepath):
        print(f"✓ Already exists: {filename}")
        return True
    
    print(f"⬇ Downloading: {filename}...")
    response = requests.get(url, stream=True)
    
    if response.status_code == 200:
        with open(filepath, 'wb') as f:
            for chunk in response.iter_content(chunk_size=8192):
                f.write(chunk)
        print(f"✓ Downloaded: {filename}")
        return True
    else:
        print(f"✗ Failed to download: {filename}")
        return False

def main():
    # Search queries for Islamic/peaceful backgrounds
    queries = [
        "ocean waves",
        "sea sunset",
        "ocean peaceful",
        "water nature",
        "beach waves"
    ]
    
    print("=" * 50)
    print("Downloading background videos from Pexels...")
    print("=" * 50)
    
    video_count = 0
    
    for query in queries:
        print(f"\n🔍 Searching for: '{query}'")
        results = search_videos(query, orientation="portrait", per_page=3)
        
        if not results or 'videos' not in results:
            print("No results found")
            continue
        
        for video in results['videos']:
            # Get the best quality video file (HD if available)
            video_files = video.get('video_files', [])
            
            # Filter for portrait/vertical videos
            portrait_files = [f for f in video_files if f.get('width', 0) < f.get('height', 0)]
            
            if portrait_files:
                # Get the highest quality portrait video
                best_file = max(portrait_files, key=lambda x: x.get('width', 0))
                
                video_url = best_file['link']
                video_id = video['id']
                filename = f"pexels_{query.replace(' ', '_')}_{video_id}.mp4"
                
                if download_video(video_url, filename):
                    video_count += 1
                
                # Limit total downloads
                if video_count >= 5:
                    break
        
        if video_count >= 5:
            break
    
    print("\n" + "=" * 50)
    print(f"✓ Downloaded {video_count} background videos!")
    print(f"✓ Saved to: {VIDEO_DIR}")
    print("=" * 50)

if __name__ == "__main__":
    main()
