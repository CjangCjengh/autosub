import whisper
import argparse
from pathlib import Path
import sys
import torch
import subprocess
import os
import shutil
import json
import soundfile as sf
from multiprocessing import Pool, current_process

def format_time(seconds: float) -> str:
    '''Converts seconds to SRT time format (HH:MM:SS,ms).'''
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    milliseconds = int((seconds - int(seconds)) * 1000)
    return f'{hours:02d}:{minutes:02d}:{secs:02d},{milliseconds:03d}'

# Global variable for model caching in each process - THIS IS NOT USED ANYMORE, but keeping the comment for context
# model_cache = {}

def transcribe_chunks_on_gpu(args):
    '''
    Worker function for parallel transcription.
    This function is executed in a separate process.
    It loads a single model onto a specific GPU and processes a list of audio chunks.
    '''
    chunk_paths, lang, gpu_id = args
    device = f'cuda:{gpu_id}'
    
    print(f'Process {current_process().pid} (GPU {gpu_id}) loading model...')
    model = whisper.load_model('large-v3', device=device)
    
    all_segments = []
    for chunk_path in chunk_paths:
        print(f'Process {current_process().pid} (GPU {gpu_id}) transcribing {chunk_path}...')
        result = model.transcribe(str(chunk_path), verbose=False, language=lang)
        
        # The filename is like 'startms_endms.wav'
        try:
            start_time_samples = int(Path(chunk_path).stem.split('_')[0])
        except (ValueError, IndexError):
            print(f'Warning: Could not parse start time from filename {chunk_path.name}. Skipping segment timing.', file=sys.stderr)
            continue
            
        for segment in result['segments']:
            start_offset_seconds = start_time_samples / 16000.0 # Correctly convert samples to seconds
            start = start_offset_seconds + segment['start']
            end = start_offset_seconds + segment['end']
            text = segment['text'].strip()
            all_segments.append({'start': start, 'end': end, 'text': text})
            
    return all_segments

def main():
    '''
    Main function to transcribe a video file and generate an SRT file.
    '''
    parser = argparse.ArgumentParser(description='Transcribe a video file to an SRT subtitle file using Whisper.')
    parser.add_argument('video_path', help='Path to the video file.')
    parser.add_argument('--lang', help='Language of the video. If not specified, Whisper will auto-detect it.')
    parser.add_argument('--force', action='store_true', help='Force re-processing of all steps, ignoring any cached files.')
    parser.add_argument('--merge-gap', type=float, default=0.5, help='Merge VAD segments separated by less than this duration (in seconds).')
    args = parser.parse_args()

    video_path = Path(args.video_path)

    if not video_path.is_file():
        print(f'Error: The file {video_path} does not exist.', file=sys.stderr)
        sys.exit(1)

    srt_path = video_path.with_suffix('.srt')
    
    # Use a persistent cache directory
    temp_dir_path = Path(f'./{video_path.stem}_temp')
    if args.force and temp_dir_path.exists():
        print('Force flag detected. Clearing cache directory...')
        shutil.rmtree(temp_dir_path)
    temp_dir_path.mkdir(exist_ok=True)

    # --- Step 1: Extract audio ---
    audio_path = temp_dir_path / 'audio.wav'
    if not audio_path.exists():
        print('Step 1: Extracting audio from video...')
        try:
            subprocess.run(['ffmpeg', '-i', str(video_path), '-vn', '-acodec', 'pcm_s16le', '-ar', '16000', '-ac', '1', str(audio_path)], check=True, capture_output=True)
        except (subprocess.CalledProcessError, FileNotFoundError) as e:
            print(f'Error extracting audio: {e}', file=sys.stderr)
            if isinstance(e, subprocess.CalledProcessError):
                print(e.stderr.decode('utf-8'), file=sys.stderr)
            sys.exit(1)
    else:
        print('Step 1: Audio already extracted (cached).')

    # --- Step 2: Separate vocals ---
    demucs_output_dir = temp_dir_path / 'htdemucs' / Path(audio_path.stem)
    vocals_path = demucs_output_dir / 'vocals.wav'
    if not vocals_path.exists():
        print('Step 2: Separating vocals from background music with Demucs...')
        try:
            subprocess.run(['demucs', '--two-stems=vocals', '-o', str(temp_dir_path), str(audio_path)], check=True, capture_output=True)
        except (subprocess.CalledProcessError, FileNotFoundError) as e:
            print(f'Error running Demucs: {e}', file=sys.stderr)
            if isinstance(e, subprocess.CalledProcessError):
                print(e.stderr.decode('utf-8'), file=sys.stderr)
            sys.exit(1)
        
        if not vocals_path.is_file():
            print(f'Error: Demucs did not produce the expected vocals.wav file.', file=sys.stderr)
            sys.exit(1)
    else:
        print('Step 2: Vocals already separated (cached).')

    # --- Step 3: Detect speech segments ---
    timestamps_path = temp_dir_path / 'speech_timestamps.json'
    if not timestamps_path.exists():
        print('Step 3: Detecting speech segments with Silero VAD...')
        try:
            model, utils = torch.hub.load(repo_or_dir='snakers4/silero-vad', model='silero_vad')
            (get_speech_timestamps, save_audio, read_audio, VADIterator, collect_chunks) = utils
            
            wav = read_audio(str(vocals_path), sampling_rate=16000)
            speech_timestamps = get_speech_timestamps(wav, model, sampling_rate=16000)

            # Merge segments that are close to each other
            if args.merge_gap > 0 and speech_timestamps:
                print(f'Merging VAD segments with gap < {args.merge_gap}s...')
                max_gap_samples = int(args.merge_gap * 16000) # sample rate is 16000
                
                merged_timestamps = [speech_timestamps[0]]
                for next_ts in speech_timestamps[1:]:
                    last_ts = merged_timestamps[-1]
                    if next_ts['start'] - last_ts['end'] < max_gap_samples:
                        last_ts['end'] = next_ts['end'] # Merge
                    else:
                        merged_timestamps.append(next_ts) # Don't merge
                
                original_count = len(speech_timestamps)
                speech_timestamps = merged_timestamps
                print(f'Merged {original_count} segments into {len(speech_timestamps)}.')

            with open(timestamps_path, 'w') as f:
                json.dump(speech_timestamps, f)
        except Exception as e:
            print(f'Error during Silero VAD processing: {e}', file=sys.stderr)
            sys.exit(1)
    else:
        print('Step 3: Speech segments already detected (cached).')
        with open(timestamps_path, 'r') as f:
            speech_timestamps = json.load(f)

    # --- Step 4: Prepare audio chunks ---
    audio_chunks_dir = temp_dir_path / 'chunks'
    audio_chunks_dir.mkdir(exist_ok=True)
    chunk_paths = sorted(list(audio_chunks_dir.glob('*.wav')))
    
    if not chunk_paths:
        print('Step 4: Preparing audio chunks for transcription...')
        wav = read_audio(str(vocals_path), sampling_rate=16000)
        # We need save_audio from the VAD utils
        _, utils = torch.hub.load(repo_or_dir='snakers4/silero-vad', model='silero_vad')
        (_, save_audio, _, _, _) = utils
        for i, ts in enumerate(speech_timestamps):
            start = ts['start']
            end = ts['end']
            chunk = wav[start:end]
            # Use start time in ms for unique filenames
            chunk_path = audio_chunks_dir / f'{start}_{end}.wav'
            save_audio(chunk_path, chunk, sampling_rate=16000)
        chunk_paths = sorted(list(audio_chunks_dir.glob('*.wav')))
    else:
        print('Step 4: Audio chunks already prepared (cached).')

    # --- Step 5: Transcribe audio chunks ---
    segments_path = temp_dir_path / 'all_segments.json'
    if not segments_path.exists():
        print('Step 5: Transcribing audio chunks in parallel...')
        num_gpus = torch.cuda.device_count()
        if num_gpus == 0:
            print('Error: No CUDA-enabled GPUs found.', file=sys.stderr)
            sys.exit(1)
            
        print(f'Found {num_gpus} GPUs. Starting transcription on {len(chunk_paths)} chunks.')
        
        # Group chunks by GPU
        tasks_by_gpu = [[] for _ in range(num_gpus)]
        for i, path in enumerate(chunk_paths):
            gpu_id = i % num_gpus
            tasks_by_gpu[gpu_id].append(path)

        pool_args = []
        for gpu_id, paths in enumerate(tasks_by_gpu):
            if paths:
                pool_args.append((paths, args.lang, gpu_id))

        all_segments = []
        with Pool(processes=num_gpus) as pool:
            results = pool.map(transcribe_chunks_on_gpu, pool_args)
            for res in results:
                all_segments.extend(res)

        all_segments.sort(key=lambda x: x['start'])
        with open(segments_path, 'w', encoding='utf-8') as f:
            json.dump(all_segments, f, ensure_ascii=False, indent=2)
    else:
        print('Step 5: Transcription already complete (cached).')
        with open(segments_path, 'r', encoding='utf-8') as f:
            all_segments = json.load(f)

    # --- Step 6: Generate SRT file ---
    print(f'Step 6: Generating SRT file at {srt_path}')
    with open(srt_path, 'w', encoding='utf-8') as srt_file:
        for i, segment in enumerate(all_segments, start=1):
            start_time = format_time(segment['start'])
            end_time = format_time(segment['end'])
            text = segment['text']
            
            srt_file.write(f'{i}\n')
            srt_file.write(f'{start_time} --> {end_time}\n')
            srt_file.write(f'{text}\n\n')

    shutil.rmtree(temp_dir_path)
    print(f'Transcription complete.')

if __name__ == '__main__':
    main()
