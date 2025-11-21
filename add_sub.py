import os
import argparse
import textwrap
from moviepy import VideoFileClip, TextClip, CompositeVideoClip
from moviepy.video.tools.subtitles import SubtitlesClip

def find_srt_file(video_path):
    '''Find the corresponding SRT file in the same directory as the video.'''
    base, _ = os.path.splitext(video_path)
    srt_path = base + '.srt'
    if os.path.exists(srt_path):
        return srt_path
    return None

def main():
    '''Main function to parse arguments and call the burn-in function.'''
    parser = argparse.ArgumentParser(description='Burn SRT subtitles into a video.')
    parser.add_argument('video_path', help='Path to the input video file.')
    args = parser.parse_args()

    video_path = args.video_path
    
    # 1. Check if the video file exists
    if not os.path.isfile(video_path):
        print(f'Error: Video file not found -> {video_path}')
        return

    # 2. Find the corresponding SRT file
    srt_path = find_srt_file(video_path)
    if not srt_path:
        # Construct the expected SRT filename for the error message
        expected_srt = os.path.basename(os.path.splitext(video_path)[0]) + '.srt'
        print(f'Error: SRT file not found in the same directory. Expected: {expected_srt}')
        return

    print(f'Found video: {video_path}')
    print(f'Found subtitles: {srt_path}')

    # 3. Define the output file path
    base, ext = os.path.splitext(video_path)
    output_path = f'{base}_subtitled{ext}'

    print(f'Processing video. Output file will be: {output_path}')

    # 4. Load the video
    video = VideoFileClip(video_path)

    font_size = 48
    
    # Heuristic for manual line wrapping calculation.
    # Estimate the maximum number of characters that can fit on one line
    # to manually calculate the clip height for wrapped text.
    text_clip_width = int(video.w * 0.9)
    # The average character width is a rough guess. A multiplier of 0.65 is a compromise
    # between wide CJK characters and narrow Latin characters.
    avg_char_pixel_width = font_size * 0.65
    max_chars_per_line = int(text_clip_width / avg_char_pixel_width) if avg_char_pixel_width > 0 else 50

    def calculate_line_count(text, max_chars):
        '''Calculates total lines, accounting for manual and automatic wrapping.'''
        total_lines = 0
        manual_lines = text.split('\n')
        for line in manual_lines:
            wrapped_lines = textwrap.wrap(
                line, 
                width=max_chars,
                break_long_words=True, 
                replace_whitespace=False
            )
            # An empty line (e.g., from '\n\n') should still count as one line.
            total_lines += len(wrapped_lines) if wrapped_lines else 1
        return total_lines

    generator = lambda txt: TextClip(
        text=txt,
        font='fonts/NotoSansCJKsc-Regular.otf',  # Use a font that supports Chinese, English, and Vietnamese.
        font_size=font_size,
        color='white',
        stroke_color='black',
        stroke_width=2,
        method='caption',
        size=(text_clip_width, calculate_line_count(txt, max_chars_per_line) * int(font_size * 1.8)),
        text_align='center'
    )

    # 5. Load the subtitles file
    subtitles = SubtitlesClip(srt_path, make_textclip=generator, encoding='utf-8')

    # 6. Overlay the subtitles on the video
    final_clip = CompositeVideoClip([video, subtitles.with_position(lambda t: ('center', video.h * 0.95 - subtitles.get_frame(t).shape[0]))])

    # 7. Write the final clip to a file
    final_clip.write_videofile(output_path, audio_codec='aac', codec='libx264')
    
    video.close()
    final_clip.close()
    
    print('\nProcessing complete!')


if __name__ == '__main__':
    main()
