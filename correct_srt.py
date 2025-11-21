import os
import re
import argparse
import pathlib
import openai
import base64
import mimetypes
import concurrent.futures
from tqdm import tqdm
from dotenv import load_dotenv

load_dotenv()


def get_audio_mime_type(file_path):
    mime_type, _ = mimetypes.guess_type(file_path)
    return mime_type or 'application/octet-stream'


def correct_srt_with_gemini(audio_file_path, srt_content):
    '''
    Calls API to correct the SRT file.
    '''
    client = openai.OpenAI(
        api_key=os.getenv('OPENAI_API_KEY'),
        base_url=os.getenv('OPENAI_API_BASE'),
    )
    
    srt_content = srt_content.strip()
    if srt_content:
        prompt = f'''```srt
{srt_content}
```
上面是一段音频与其对应的字幕文件，请你修正字幕文件中的错误（多句、漏句、多字、漏字、错字等等），修改时尽量不去动时间戳，并将它改成双语字幕（原语言和简体中文，上面中文，下面原语言，句子结尾不需要句号），输出修改后的SRT文件（注意时间戳的小时为0也不能省略），输出格式：
```srt
```'''
    else:
        prompt = '''这是一段音频，请为它生成双语字幕（原语言和简体中文，上面中文，下面原语言，句子结尾不需要句号），并输出SRT文件（注意时间戳的小时为0也不能省略）。输出格式：
```srt
```'''
    
    print(f'Encoding file: {audio_file_path}')
    
    # Read and encode the audio file
    with open(audio_file_path, 'rb') as audio_file:
        encoded_audio = base64.b64encode(audio_file.read()).decode('utf-8')

    mime_type = get_audio_mime_type(audio_file_path)
    audio_data_uri = f'data:{mime_type};base64,{encoded_audio}'
    
    print('Generating content...')
    response = client.chat.completions.create(
        model='gemini-2.5-pro',
        messages=[
            {
                'role': 'user',
                'content': [
                    {'type': 'text', 'text': prompt},
                    {
                        'type': 'image_url',
                        'image_url': {
                            'url': audio_data_uri
                        }
                    },
                ]
            }
        ],
    )
    
    return response.choices[0].message.content

def process_file_pair(mp3_file):
    '''
    Processes a single mp3 file and its corresponding srt file.
    '''
    srt_file = mp3_file.with_suffix('.srt')
    if srt_file.exists():
        print(f'Processing pair: {mp3_file.name} and {srt_file.name}')
        
        try:
            with open(srt_file, 'r', encoding='utf-8') as f:
                srt_content = f.read()
            
            corrected_srt = correct_srt_with_gemini(str(mp3_file), srt_content)

            corrected_srt_match = re.search(r'```srt(.*)```', corrected_srt, re.DOTALL)
            if corrected_srt_match:
                corrected_srt = corrected_srt_match.group(1).strip()
            else:
                corrected_srt = corrected_srt.strip()


            with open(srt_file, 'w', encoding='utf-8') as f:
                f.write(corrected_srt)
            
        except Exception as e:
            print(f'An error occurred while processing {mp3_file.name}: {e}')

def main():
    '''
    Main function to process SRT files in a folder.
    '''
    parser = argparse.ArgumentParser(description='Correct SRT files in a folder using Gemini API.')
    parser.add_argument('folder', type=str, help='The folder containing .mp3 and .srt files.')
    parser.add_argument('-t', '--threads', type=int, default=5, help='Number of threads for concurrent processing.')
    args = parser.parse_args()

    input_folder = pathlib.Path(args.folder)
    if not input_folder.is_dir():
        print(f'Error: {args.folder} is not a valid directory.')
        return

    mp3_files = [f for f in input_folder.glob('*.mp3') if f.with_suffix('.srt').exists()]

    with concurrent.futures.ThreadPoolExecutor(max_workers=args.threads) as executor:
        list(tqdm(executor.map(process_file_pair, mp3_files), total=len(mp3_files), desc='Correcting SRTs'))


if __name__ == '__main__':
    main()
