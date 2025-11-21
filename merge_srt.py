import os
import sys
import argparse
import pysrt
from moviepy import AudioFileClip
import shutil
from tqdm import tqdm

def merge_srt_files(folder_path):
    '''
    Merges all SRT files in a directory into a single SRT file.
    '''
    if not os.path.isdir(folder_path):
        print(f'Error: Directory not found at {folder_path}')
        return

    srt_files = [f for f in os.listdir(folder_path) if f.endswith('.srt')]
    if not srt_files:
        print(f'No SRT files found in {folder_path}')
        return

    # Sort files numerically (e.g., 1.srt, 2.srt, 10.srt)
    try:
        srt_files.sort(key=lambda x: int(os.path.splitext(x)[0]))
    except ValueError:
        print('Error: SRT files are not named with sequential numbers.')
        return
        
    print(f'Found {len(srt_files)} SRT files to merge.')

    merged_subs = pysrt.SubRipFile()
    time_offset_ms = 0

    for srt_filename in tqdm(srt_files):
        srt_path = os.path.join(folder_path, srt_filename)
        subs = pysrt.open(srt_path)

        # Shift subtitles by the current time offset
        subs.shift(milliseconds=time_offset_ms)
        merged_subs.extend(subs)

        # Calculate the duration of the corresponding audio file to find the next offset
        base, _ = os.path.splitext(srt_filename)
        mp3_path = os.path.join(folder_path, base + '.mp3')

        if os.path.exists(mp3_path):
            audio_clip = AudioFileClip(mp3_path)
            # Add a small buffer to avoid overlapping subtitles
            duration_ms = int(audio_clip.duration * 1000)
            time_offset_ms += duration_ms
            audio_clip.close()
        else:
            print(f'Warning: Corresponding MP3 file not found for {srt_filename}. Timing may be incorrect.')
            # Fallback to last subtitle's end time if audio is missing
            if len(subs) > 0:
                last_sub_end_ms = subs[-1].end.to_ordinal() - time_offset_ms # Get original end time
                time_offset_ms += last_sub_end_ms
    
    # Renumber all subtitles sequentially
    for i, sub in enumerate(merged_subs, start=1):
        sub.index = i
        
    # Save the merged SRT file
    parent_dir = os.path.dirname(os.path.abspath(folder_path))
    folder_name = os.path.basename(os.path.abspath(folder_path))
    
    # Assuming folder name is like 'video_clip', output 'video.srt'
    if folder_name.endswith('_clip'):
        output_basename = folder_name[:-5]
    else:
        output_basename = folder_name

    output_srt_path = os.path.join(parent_dir, f'{output_basename}.srt')
    merged_subs.save(output_srt_path, encoding='utf-8')
    print(f'Successfully merged SRT files to: {output_srt_path}')

    # Delete the folder
    try:
        shutil.rmtree(folder_path)
        print(f'Successfully deleted directory: {folder_path}')
    except OSError as e:
        print(f'Error deleting folder {folder_path}: {e.strerror}')


def main():
    parser = argparse.ArgumentParser(description='Merge SRT files from a directory and delete the directory.')
    parser.add_argument('folder_path', type=str, help='Path to the directory containing SRT and MP3 clips.')
    
    if len(sys.argv) == 1:
        parser.print_help(sys.stderr)
        sys.exit(1)
        
    args = parser.parse_args()
    
    merge_srt_files(args.folder_path)

if __name__ == '__main__':
    main()
