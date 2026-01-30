import os
import requests
import random
import time
from flask import Flask, render_template, request, jsonify, send_file
from PIL import Image, ImageDraw, ImageFont
import arabic_reshaper
from bidi.algorithm import get_display

# MoviePy imports - targeting v2.0+ structure
try:
    from moviepy import VideoFileClip, AudioFileClip, ImageClip, CompositeVideoClip, concatenate_audioclips, ColorClip, concatenate_videoclips
    import moviepy.video.fx as vfx
except ImportError:
    # Fallback for old versions if needed
    from moviepy.editor import VideoFileClip, AudioFileClip, ImageClip, CompositeVideoClip, concatenate_audioclips, ColorClip, concatenate_videoclips
    import moviepy.video.fx.all as vfx

app = Flask(__name__, template_folder='.', static_folder='static')

# Global progress tracker
generation_status = {
    "percent": 0,
    "status": "idle",
    "ready": False,
    "video_url": "",
    "error": ""
}

import threading

def run_in_background(target, args):
    thread = threading.Thread(target=target, args=args)
    thread.daemon = True
    thread.start()

class ProgressLogger:
    def __call__(self, **kwargs):
        # MoviePy 2.0+ proglog integration
        pass
    
    def __init__(self):
        self.bars = {}

    def callback(self, **kwargs):
        # This is for custom integration with other loggers if needed
        pass

# Implementing a basic logger for MoviePy
from proglog import ProgressBarLogger

class MyBarLogger(ProgressBarLogger):
    def callback(self, **kwargs):
        bars = self.state.get('bars', {})
        if 't' in bars:
            b = bars['t']
            if b['total'] > 0:
                percent = int((b['index'] / b['total']) * 100)
                # Cap at 99% during writing to avoid false finish
                generation_status["percent"] = min(99, percent)
                generation_status["status"] = "جاري دمج الفيديو (المرحلة 1)..."
        elif 'chunk' in bars:
             b = bars['chunk']
             if b['total'] > 0:
                percent = int((b['index'] / b['total']) * 100)
                generation_status["percent"] = min(99, percent)
                generation_status["status"] = "جاري حفظ الملف النهائي..."

@app.route('/api/progress')
def get_progress():
    return jsonify(generation_status)

# --- CONFIG ---
PEXELS_API_KEY = "vArH1bZzFqOjjexKTT5edmr23WxVJcAkGt0awzOvX20IAvScG9pINZeZ"
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
VIDEO_INPUT_DIR = os.path.join(BASE_DIR, 'video')
AUDIO_TEMP_DIR = os.path.join(BASE_DIR, 'audio')
VISION_TEMP_DIR = os.path.join(BASE_DIR, 'vision')
OUTPUT_DIR = os.path.join(BASE_DIR, 'outputs')

CACHE_DIR = os.path.join(BASE_DIR, 'cache')
for d in [VIDEO_INPUT_DIR, AUDIO_TEMP_DIR, VISION_TEMP_DIR, OUTPUT_DIR, CACHE_DIR]:
    os.makedirs(d, exist_ok=True)

# Cache mapping
AYAH_CACHE = {} 

def cleanup_old_files(directory, max_files=10):
    files = [os.path.join(directory, f) for f in os.listdir(directory)]
    if len(files) > max_files:
        files.sort(key=os.path.getmtime)
        for f in files[:-max_files]:
            try: os.remove(f)
            except: pass

# Reciters
RECITERS = {
    "Mishary Alafasy": "Alafasy_128kbps",
    "Mahmoud Khalil Al-Husary": "Husary_128kbps",
    "Abdulbasit Abdulsamad": "Abdul_Basit_Murattal_192kbps",
    "Maher Al Muaiqly": "MaherAlMuaiqly128kbps",
    "Saad Al-Ghamdi": "Ghamadi_40kbps",
    "Yasser Al-Dosari": "Yasser_Ad-Dussary_128kbps"
}

@app.route('/')
def index():
    return send_file('UI.html')

@app.route('/api/reciters')
def get_reciters():
    return jsonify(RECITERS)

@app.route('/api/surahs')
def get_surahs():
    try:
        response = requests.get("http://api.alquran.cloud/v1/surah")
        return jsonify(response.json()['data']) if response.status_code == 200 else (jsonify({"error": "Failed"}), 500)
    except Exception as e:
        return jsonify({"error": str(e)}), 500

def get_pexels_video(query="nature"):
    """Fetch a random vertical video from Pexels"""
    url = f"https://api.pexels.com/videos/search?query={query}&orientation=portrait&per_page=15"
    headers = {"Authorization": PEXELS_API_KEY}
    try:
        r = requests.get(url, headers=headers)
        if r.status_code == 200:
            videos = r.json().get('videos', [])
            if videos:
                vid = random.choice(videos)
                # Get mobile size link
                video_files = vid.get('video_files', [])
                best_file = next((f for f in video_files if f['width'] < f['height']), video_files[0])
                link = best_file['link']
                
                filename = f"pexels_{vid['id']}.mp4"
                path = os.path.join(VIDEO_INPUT_DIR, filename)
                
                if not os.path.exists(path):
                    print(f"Downloading Pexels video: {filename}")
                    v_data = requests.get(link).content
                    with open(path, 'wb') as f:
                        f.write(v_data)
                return path
    except Exception as e:
        print(f"Pexels error: {e}")
    return None

def get_pexels_videos(query="nature", count=3):
    """Fetch multiple random vertical videos from Pexels with retry and fallback"""
    url = f"https://api.pexels.com/videos/search?query={query}&orientation=portrait&per_page=25"
    headers = {"Authorization": PEXELS_API_KEY}
    paths = []
    try:
        r = requests.get(url, headers=headers, timeout=10)
        if r.status_code == 200:
            videos = r.json().get('videos', [])
            if videos:
                # Prioritize high quality but not too huge
                selected_vids = random.sample(videos, min(len(videos), count * 2))
                for vid in selected_vids:
                    video_files = vid.get('video_files', [])
                    # Find a good portrait file (width < height)
                    best_file = None
                    # Try to find HD portrait
                    for vf in video_files:
                        if vf['width'] < vf['height'] and 720 <= vf['width'] <= 1080:
                            best_file = vf
                            break
                    if not best_file:
                        best_file = next((f for f in video_files if f['width'] < f['height']), video_files[0])
                    
                    link = best_file['link']
                    filename = f"pexels_{vid['id']}.mp4"
                    path = os.path.join(VIDEO_INPUT_DIR, filename)
                    
                    if not os.path.exists(path):
                        print(f"Downloading Pexels video: {filename}")
                        v_data = requests.get(link, timeout=20).content
                        with open(path, 'wb') as f:
                            f.write(v_data)
                    paths.append(path)
                    if len(paths) >= count:
                        break
    except Exception as e:
        print(f"Pexels error: {e}")
    
    # Fallback to local videos if Pexels fails or returns nothing
    if not paths:
        local_vids = [os.path.join(VIDEO_INPUT_DIR, f) for f in os.listdir(VIDEO_INPUT_DIR) if f.endswith(('.mp4', '.mov'))]
        if local_vids:
            paths = random.sample(local_vids, min(len(local_vids), count))
            
    return paths

def create_text_image(text, size=(720, 1280), font_size=60, font_name="arial.ttf"):
    """Create a high-quality Arabic text image with clear top-to-bottom layout"""
    img = Image.new('RGBA', size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    
    configuration = {
        'delete_harakat': False,
        'support_ligatures': False, 
        'shift_harakat_position': True,
    }
    reshaper = arabic_reshaper.ArabicReshaper(configuration=configuration)
    reshaped_text = reshaper.reshape(text)
    bidi_text = get_display(reshaped_text)
    
    # System font paths for Windows
    win_fonts = [
        "C:\\Windows\\Fonts\\amiri-regular.ttf",
        "C:\\Windows\\Fonts\\tradbdo.ttf",
        "C:\\Windows\\Fonts\\tahoma.ttf",
        "C:\\Windows\\Fonts\\arial.ttf",
        "C:\\Windows\\Fonts\\simpo.ttf"
    ]
    
    static_font_path = os.path.join(BASE_DIR, 'static', font_name) if font_name else None
    search_list = [font_name, static_font_path] + win_fonts if font_name else win_fonts
    
    temp_font = None
    for f in search_list:
        try:
            if os.path.exists(f): 
                temp_font = ImageFont.truetype(f, font_size)
                break
        except: continue
    if not temp_font: temp_font = ImageFont.load_default()

    # Calculate wrapping (Clear structure from top to bottom)
    max_w = size[0] * 0.85 
    lines = []
    words = bidi_text.split()
    current_line = ""
    
    for word in words:
        test_line = f"{current_line} {word}".strip()
        bbox = draw.textbbox((0, 0), test_line, font=temp_font)
        if bbox[2] - bbox[0] < max_w:
            current_line = test_line
        else:
            if current_line: lines.append(current_line)
            current_line = word
    lines.append(current_line)
    
    # Position: Centered vertical block
    line_spacing = 30
    total_height = len(lines) * (font_size + line_spacing)
    current_y = (size[1] - total_height) // 2
    
    for line in lines:
        bbox = draw.textbbox((0, 0), line, font=temp_font)
        w = bbox[2] - bbox[0]
        current_x = (size[0] - w) // 2
        
        # Clean, Strong Shadow (Classic Style)
        # One strong offset for sharp readability
        shadow_offset = 4
        draw.text((current_x + shadow_offset, current_y + shadow_offset), line, font=temp_font, fill=(0,0,0,230))
            
        # Main Pure White Text
        draw.text((current_x, current_y), line, font=temp_font, fill=(255,255,255,255))
        current_y += font_size + line_spacing
        
    return img

def create_watermark(text="malek_abdo", size=(720, 80), font_size=30):
    """Create a subtle watermark image for the bottom center at 720p"""
    img = Image.new('RGBA', size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    
    try:
        font = ImageFont.truetype("arial.ttf", font_size)
    except:
        font = ImageFont.load_default()
        
    bbox = draw.textbbox((0, 0), text, font=font)
    w = bbox[2] - bbox[0]
    h = bbox[3] - bbox[1]
    
    x = (size[0] - w) // 2
    y = (size[1] - h) // 2
    
    # Very subtle text
    draw.text((x, y), text, font=font, fill=(255, 255, 255, 100))
    return img

@app.route('/generate', methods=['POST'])
def generate_reel():
    global generation_status
    data = request.json
    
    # Reset status
    generation_status = {
        "percent": 0,
        "status": "جاري البدء...",
        "ready": False,
        "video_url": "",
        "error": ""
    }
    
    run_in_background(generate_task, (data,))
    return jsonify({"success": True, "message": "Started"})

def generate_task(data):
    global generation_status
    rec_id, surah_num = data.get('reciter'), data.get('surah')
    start, end = int(data.get('startAyah')), int(data.get('endAyah'))
    bg_choice = data.get('background')
    font_type = data.get('fontType', 'arial.ttf')

    print(f"--- Starting Task for Surah {surah_num} ({start}-{end}) ---")
    
    try:
        # 1. Assets
        audio_paths = [None] * (end - start + 1)
        img_paths = [None] * (end - start + 1)
        
        import concurrent.futures

        def process_ayah(idx, i_num):
            s_str, a_str = str(surah_num).zfill(3), str(i_num).zfill(3)
            
            # Audio
            a_url = f"https://everyayah.com/data/{rec_id}/{s_str}{a_str}.mp3"
            a_path = os.path.abspath(os.path.join(AUDIO_TEMP_DIR, f"{s_str}{a_str}.mp3"))
            
            if not os.path.exists(a_path):
                try:
                    r = requests.get(a_url, timeout=15)
                    if r.status_code == 200:
                        with open(a_path, 'wb') as f: f.write(r.content)
                    else:
                        raise Exception(f"Audio 404: {a_url}")
                except Exception as e:
                    print(f"DL Error Ayah {i_num}: {e}")
                    raise e
            
            # Text Image
            img_path = os.path.join(VISION_TEMP_DIR, f"{s_str}{a_str}_{font_type}.png")
            if not os.path.exists(img_path):
                t_url = f"http://api.alquran.cloud/v1/ayah/{surah_num}:{i_num}/ar.alafasy"
                res = requests.get(t_url).json()
                text = res['data']['text']
                
                if i_num == 1 and surah_num != 1 and text.startswith("بِسْمِ"):
                     text = text.replace("بِسْمِ ٱللَّهِ ٱلرَّحْمَٰنِ ٱلرَّحِيمِ", "").strip()
                     
                create_text_image(text, font_name=font_type).save(img_path)
            
            return idx, a_path, img_path

        generation_status["status"] = "جاري تحميل الأصوات والصور بشكل متوازي..."
        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as executor:
            futures = []
            for idx, i in enumerate(range(start, end + 1)):
                futures.append(executor.submit(process_ayah, idx, i))
            
            for future in concurrent.futures.as_completed(futures):
                try:
                    idx, a_p, i_p = future.result()
                    audio_paths[idx] = a_p
                    img_paths[idx] = i_p
                    curr_percent = int((len([x for x in audio_paths if x]) / len(audio_paths)) * 20)
                    generation_status["percent"] = curr_percent
                except Exception as e:
                    raise e

        # 2. Background (Limit to 1 for speed if possible, or simple concat)
        generation_status["status"] = "جاري جلب خلفية سريعة..."
        generation_status["percent"] = 20
        
        # Reduced number of videos for speed
        num_vids = 1 if (end - start + 1) < 5 else 2 
        categories = ["desert", "nature", "sea", "ocean", "stars", "mountains", "sunset", "clouds"]
        
        if bg_choice == "auto" or not bg_choice:
            bg_video_paths = get_pexels_videos(random.choice(categories), count=num_vids)
        elif bg_choice in categories:
            bg_video_paths = get_pexels_videos(bg_choice, count=num_vids)
        else:
            file_path = os.path.join(VIDEO_INPUT_DIR, bg_choice)
            bg_video_paths = [file_path] if os.path.exists(file_path) else get_pexels_videos(random.choice(categories), count=1)

        if not bg_video_paths:
             print("WARNING: No background videos found. Using fallback solid color.")
             # Do not raise exception, we will handle empty list below

        # 3. Montage Setup
        generation_status["status"] = "جاري معالجة الفيديو والمونتاج..."
        generation_status["percent"] = 30
        
        output_name = f"reel_{int(time.time())}.mp4"
        output_path = os.path.join(OUTPUT_DIR, output_name)
        
        audio_clips = [AudioFileClip(a) for a in audio_paths]
        total_duration = sum(c.duration for c in audio_clips)
        
        # Background Montage - Simplify for speed (use 720p for faster render)
        # Background Montage
        bg_clips = []
        if bg_video_paths:
            for p in bg_video_paths:
                try:
                    bg = VideoFileClip(p).without_audio()
                    # Fast resize/crop
                    bg = bg.resized(height=1280) 
                    w, h = bg.size
                    bg = bg.cropped(x1=(w-720)//2, y1=0, x2=(w-720)//2+720, y2=1280)
                    bg_clips.append(bg)
                except Exception as e:
                    print(f"Error loading video {p}: {e}")
        
        # Fallback if no clips loaded
        if not bg_clips:
            # Create a dynamic animated gradient-like background or just solid
            # Moving color background to make it 'alive'
            bg_clips.append(ColorClip(size=(720, 1280), color=(20, 30, 50), duration=10))

        # Using method='chain' is faster and more stable for same-size clips
        bg_montage = concatenate_videoclips(bg_clips, method="chain") if len(bg_clips) > 1 else bg_clips[0]
        
        # Fixing Duration / Loop issues
        if bg_montage.duration is None or bg_montage.duration < total_duration:
            try:
                # In MoviePy 2.x, some clips might have None duration initially
                bg_montage = bg_montage.with_duration(bg_montage.duration if bg_montage.duration else 10) # Fallback
                bg_montage = bg_montage.loop(duration=total_duration)
            except:
                try:
                    bg_montage = bg_montage.with_effects([vfx.Loop(duration=total_duration)])
                except:
                    # Final fallback: just set duration if loop fails
                    bg_montage = bg_montage.with_duration(total_duration)
        else:
            bg_montage = bg_montage.with_duration(total_duration)

        # 4. Layers (Fast size 720x1280)
        clips = [bg_montage]
        # Dark overlay
        dark_mask = ColorClip(size=(720, 1280), color=(0,0,0), duration=total_duration).with_opacity(0.4)
        clips.append(dark_mask)
        
        # Watermark "malek_abdo" at bottom
        wm_img_path = os.path.join(VISION_TEMP_DIR, "watermark.png")
        create_watermark("malek_abdo").save(wm_img_path)
        wm_clip = (ImageClip(wm_img_path)
                   .with_duration(total_duration)
                   .with_position(('center', 1150))) # Near bottom of 1280h
        clips.append(wm_clip)
        
        curr_t = 0
        for a_clip, i_path in zip(audio_clips, img_paths):
            txt_clip = (ImageClip(i_path)
                        .with_duration(a_clip.duration)
                        .with_start(curr_t)
                        .with_position('center'))
            try:
                txt_clip = txt_clip.with_effects([vfx.FadeIn(0.4), vfx.FadeOut(0.4)])
            except:
                try: txt_clip = txt_clip.fadein(0.4).fadeout(0.4)
                except: pass
                    
            clips.append(txt_clip)
            curr_t += a_clip.duration

        final_video = CompositeVideoClip(clips, size=(720, 1280))
        final_video = final_video.with_audio(concatenate_audioclips(audio_clips))
        final_video.duration = total_duration
        
        # Professional Fade-in to fix start glitches
        try:
            final_video = final_video.fadein(0.5).fadeout(0.5)
        except:
            pass

        print(f"Writing final video: {output_path}")
        logger = MyBarLogger()
        
        # Write with very aggressive settings for speed
        final_video.write_videofile(
            output_path, 
            fps=20, # Reducing FPS to 20 for even more speed
            codec='libx264', 
            audio_codec='aac', 
            threads=6, # Increase threads 
            preset='ultrafast', 
            logger=logger,
            bitrate="1500k", # Lower bitrate for smaller file and faster save
            audio_bitrate="128k"
        )
        
        # Force 100% only AFTER writing is fully done
        generation_status["percent"] = 100
        generation_status["status"] = "تم الانتهاء بنجاح!"
        generation_status["video_url"] = output_name
        generation_status["ready"] = True
        print("Task Done!")
        
        # Clean up immediately
        final_video.close()
        for bg in bg_clips: 
            try: bg.close()
            except: pass
        for ac in audio_clips: 
            try: ac.close()
            except: pass
            
    except Exception as e:
        import traceback
        traceback.print_exc()
        generation_status["error"] = str(e)
        generation_status["status"] = "حدث خطأ أثناء المعالجة"

@app.route('/api/backgrounds')
def get_backgrounds():
    # Return empty list to remove 'ready/local' files from UI as requested
    return jsonify([])

if __name__ == '__main__':
    app.run(debug=True, port=5000)
