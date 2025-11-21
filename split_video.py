import os
import sys
import argparse
import pysrt
from moviepy import AudioFileClip
from tqdm import tqdm

def find_best_split_point(subs, target_time_ms):
    '''
    Finds the start or end time of a subtitle entry closest to the target time.
    '''
    best_split_time = 0
    min_diff = float('inf')

    for sub in subs:
        start_diff = abs(sub.start.ordinal - target_time_ms)
        if start_diff < min_diff:
            min_diff = start_diff
            best_split_time = sub.start.ordinal

        end_diff = abs(sub.end.ordinal - target_time_ms)
        if end_diff < min_diff:
            min_diff = end_diff
            best_split_time = sub.end.ordinal
    
    return best_split_time

def split_media(video_path, segment_duration_seconds=600):
    '''
    Splits the audio track and SRT file of a video into segments.
    '''
    if not os.path.exists(video_path):
        print(f'Error: Video file not found at {video_path}')
        return

    base, _ = os.path.splitext(video_path)
    srt_path = base + '.srt'
    output_dir = base + '_clip'

    if not os.path.exists(srt_path):
        print(f'Error: SRT file not found at {srt_path}')
        return

    os.makedirs(output_dir, exist_ok=True)
    print(f'Created output directory: {output_dir}')

    print('Loading SRT file...')
    subs = pysrt.open(srt_path)

    print('Extracting audio track...')
    with AudioFileClip(video_path) as audio:
        total_duration_ms = int(audio.duration * 1000)

    split_points_ms = [0]
    current_target_ms = segment_duration_seconds * 1000
    
    while current_target_ms < total_duration_ms:
        split_point = find_best_split_point(subs, current_target_ms)
        if split_point > split_points_ms[-1]: # Ensure we are moving forward
             split_points_ms.append(split_point)
        current_target_ms += segment_duration_seconds * 1000

    split_points_ms.append(total_duration_ms)
    
    # Remove duplicates that might occur if a split point is found multiple times
    split_points_ms = sorted(list(set(split_points_ms)))

    print(f'Found {len(split_points_ms) - 1} split points. Starting segmentation...')
    
    for i in tqdm(range(len(split_points_ms) - 1)):
        start_ms = split_points_ms[i]
        end_ms = split_points_ms[i+1]
        
        # Segment and save audio
        clip_num = i + 1
        audio_output_path = os.path.join(output_dir, f'{clip_num}.mp3')
        
        # moviepy subclip uses seconds
        with AudioFileClip(video_path) as audio:
            audio_clip = audio.subclipped(start_ms / 1000.0, end_ms / 1000.0)
            audio_clip.write_audiofile(audio_output_path, logger=None)
        
        # Segment and save SRT
        srt_output_path = os.path.join(output_dir, f'{clip_num}.srt')
        
        # pysrt slice is exclusive for end, so we find subs that start within the segment
        segment_subs = pysrt.SubRipFile()
        for sub in subs:
            if start_ms <= sub.start.ordinal < end_ms:
                segment_subs.append(sub)

        # Renumber subtitles to start from 1
        for i, sub in enumerate(segment_subs, start=1):
            sub.index = i

        # Shift timestamps to be relative to the start of the clip
        segment_subs.shift(milliseconds=-start_ms)
        segment_subs.save(srt_output_path, encoding='utf-8')

    print('Processing complete.')

def main():
    parser = argparse.ArgumentParser(description='Split a video\'s audio and srt file into segments of roughly 10 minutes.')
    parser.add_argument('video_path', type=str, help='Path to the input video file.')
    
    if len(sys.argv) == 1:
        parser.print_help(sys.stderr)
        sys.exit(1)
        
    args = parser.parse_args()
    
    split_media(args.video_path)

if __name__ == '__main__':
    main()
