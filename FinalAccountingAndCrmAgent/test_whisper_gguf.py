"""
Test Whisper ASR with microphone recording
Press Enter to start recording, Enter again to stop, then transcribe.
"""
from pywhispercpp.model import Model
import time
import wave
import tempfile
import os

# Try to import pyaudio, install if needed
try:
    import pyaudio
except ImportError:
    print("Installing pyaudio...")
    os.system("pip install pyaudio")
    import pyaudio

# Path to your GGUF model
MODEL_PATH = r"D:\models\Whisper large v3 f16\whisper-large-v3-f16.gguf"

# Audio settings
CHUNK = 1024
FORMAT = pyaudio.paInt16
CHANNELS = 1
RATE = 16000  # Whisper expects 16kHz

def list_microphones():
    """List available microphones"""
    p = pyaudio.PyAudio()
    print("\n🎧 Available Audio Input Devices:")
    default_input = p.get_default_input_device_info()
    
    for i in range(p.get_device_count()):
        dev = p.get_device_info_by_index(i)
        if dev['maxInputChannels'] > 0:  # Input device
            marker = " ← DEFAULT" if i == default_input['index'] else ""
            print(f"  [{i}] {dev['name']}{marker}")
    
    p.terminate()
    print()

def record_audio():
    """Record audio from microphone until Enter is pressed"""
    p = pyaudio.PyAudio()
    
    # Show which mic we're using
    default_input = p.get_default_input_device_info()
    print(f"🎤 Using: {default_input['name']}")
    
    stream = p.open(format=FORMAT,
                    channels=CHANNELS,
                    rate=RATE,
                    input=True,
                    frames_per_buffer=CHUNK)
    
    print("\n🎤 Recording... Press ENTER to stop.")
    frames = []
    
    import threading
    stop_recording = threading.Event()
    
    def wait_for_enter():
        input()
        stop_recording.set()
    
    thread = threading.Thread(target=wait_for_enter)
    thread.start()
    
    while not stop_recording.is_set():
        try:
            data = stream.read(CHUNK, exception_on_overflow=False)
            frames.append(data)
        except:
            break
    
    stream.stop_stream()
    stream.close()
    p.terminate()
    
    # Save to temp file
    temp_file = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
    temp_path = temp_file.name
    temp_file.close()
    
    with wave.open(temp_path, 'wb') as wf:
        wf.setnchannels(CHANNELS)
        wf.setsampwidth(p.get_sample_size(FORMAT))
        wf.setframerate(RATE)
        wf.writeframes(b''.join(frames))
    
    duration = len(frames) * CHUNK / RATE
    print(f"✓ Recorded {duration:.1f} seconds")
    
    return temp_path

def main():
    print("="*60)
    print("WHISPER ASR - GPU ACCELERATED")
    print("="*60)
    
    # Load model
    print(f"\n📦 Loading model: {MODEL_PATH}")
    start = time.time()
    # translate=False keeps original language, language='auto' for auto-detect
    model = Model(MODEL_PATH, n_threads=4, language='auto', translate=False)
    print(f"✓ Model loaded in {time.time()-start:.2f}s")
    
    # List available microphoness
    list_microphones()
    
    while True:
        print("\n" + "-"*40)
        input("Press ENTER to start recording (or Ctrl+C to exit)...")
        
        # Record
        audio_path = record_audio()
        
        # Transcribe
        print("\n🔄 Transcribing...")
        start = time.time()
        segments = model.transcribe(audio_path)
        elapsed = time.time() - start
        
        # Show results
        print(f"\n📝 TRANSCRIPTION (took {elapsed:.2f}s):")
        print("-"*40)
        full_text = ""
        for seg in segments:
            text = seg.text.strip()
            if text:
                print(f"  [{seg.t0/100:.1f}s - {seg.t1/100:.1f}s] {text}")
                full_text += text + " "
        
        if full_text.strip():
            print("-"*40)
            print(f"FULL TEXT: {full_text.strip()}")
        else:
            print("  (No speech detected)")
        
        # Cleanup
        os.remove(audio_path)

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\nExiting...")