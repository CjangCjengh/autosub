The pipeline consists of four main scripts that can be used in sequence:

1.  **`transcribe.py` (Initial Transcription)**
    - Extracts the audio track from a video file.
    - Separates vocals using Demucs.
    - Detects speech segments using Silero VAD.
    - Transcribes the vocal track chunk-by-chunk in parallel using Whisper to generate an initial `.srt` file.

2.  **`split_video.py` (Optional, for long videos)**
    - If you have a very long video, this script splits the audio and its corresponding `.srt` file into smaller, manageable segments (e.g., 10-minute clips). This is useful for avoiding API limits and reducing processing time per segment.

3.  **`correct_srt.py` (Correction and Translation)**
    - Takes an audio file and its corresponding `.srt` file (either a single file or a folder of segments).
    - Sends the audio and subtitle text to the Gemini API.
    - The API corrects any errors in the subtitles and generates a bilingual version.

4.  **`merge_srt.py` (Optional, to finalize long videos)**
    - If you used `split_video.py`, this script merges the corrected subtitle segments back into a single, perfectly timed `.srt` file for the original video.

## Setup

Install dependencies.

```bash
pip install -r requirements.txt
```

Set up environment variables.

```
OPENAI_API_KEY="your_api_key"
OPENAI_API_BASE="your_api_base"
```

## Usage

Generate the initial SRT file:

```bash
python transcribe.py /path/to/your/video.mp4 --lang en
```

This will generate `video.srt` in the same directory.

Split the video and SRT into clips:

```bash
python split_video.py /path/to/your/video.mp4
```

This creates a folder named `video_clip/` containing numbered audio and SRT segments.

Correct all the clips in the folder:

```bash
python correct_srt.py /path/to/your/video_clip/ -t 8
```
This will process all `.mp3` and `.srt` pairs in the folder using 8 concurrent threads.

Merge the corrected SRT clips back together:

```bash
python merge_srt.py /path/to/your/video_clip/
```
This creates the final `video.srt` file next to the original video and deletes the `video_clip/` folder.
