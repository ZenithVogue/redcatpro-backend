"""Run with: python -m unittest -v test_captions_audio (requirements installed)."""
import io
import json
import math
import os
import struct
import shutil
import tempfile
import unittest
import wave
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException
from fastapi.testclient import TestClient
from PIL import Image
import main


def audio_bytes(seconds=1):
    output=io.BytesIO()
    with wave.open(output, 'wb') as handle:
        handle.setnchannels(1); handle.setsampwidth(2); handle.setframerate(44100)
        handle.writeframes(b''.join(struct.pack('<h', int(6000*math.sin(2*math.pi*440*n/44100))) for n in range(int(seconds*44100))))
    return output.getvalue()


class CaptionTests(unittest.TestCase):
    def resolve(self, source='', language='en', raw='{}', duration=12):
        return json.loads(main._resolve_captions(raw,source,duration,language))

    def test_script_replaces_placeholder_and_covers_duration(self):
        data=self.resolve('First sentence. Second sentence. Third sentence.', raw=json.dumps({'text':'Sample Burmese caption text','font_size':24}))
        self.assertEqual(len(data['items']),3)
        self.assertEqual([i['start'] for i in data['items']],[0,4,8])
        self.assertEqual(data['items'][-1]['end'],12)
        self.assertEqual(data['items'][0]['font_size'],24)
        self.assertEqual(data['items'][0]['text'],'First sentence.')

    def test_duration_placeholder_in_both_languages(self):
        for language in ('my','en'):
            data=self.resolve(language=language,duration=9)
            self.assertEqual(len(data['items']),3)
            self.assertTrue(all(main._caption_text_language(i['text'])==language for i in data['items']))

    def test_matching_language_and_timing_preserved(self):
        raw=json.dumps({'items':[{'text':{'my':'မင်္ဂလာပါ။','en':'Hello.'},'start':1,'end':3}]})
        with patch.object(main,'_gemini_text') as translate:
            item=self.resolve(raw=raw)['items'][0]
        translate.assert_not_called()
        self.assertEqual((item['text'],item['start'],item['end']),('Hello.',1,3))

    def test_language_switch_translates_source_not_stale_default(self):
        with patch.object(main,'_gemini_text',return_value='Hello world.') as translate:
            data=self.resolve('မင်္ဂလာပါ။',raw=json.dumps({'text':'Sample Burmese caption text'}))
        translate.assert_called_once()
        self.assertEqual(data['items'][0]['text'],'Hello world.')

    def test_translation_unavailable_is_explicit(self):
        with patch.object(main,'_gemini_text',side_effect=RuntimeError('offline')):
            with self.assertRaises(HTTPException) as error:
                self.resolve('မင်္ဂလာပါ။')
        self.assertEqual(error.exception.status_code,502)

    def test_disabled_and_titles(self):
        self.assertEqual(self.resolve('Hello.',raw='{"global":{"enabled":false}}')['items'],[])
        data=self.resolve('Actual narration.',raw='{"items":[{"text":"Title","role":"title"}]}')
        self.assertEqual(data['items'][0]['text'],'Actual narration.')

    def test_existing_transcript_translates_on_language_switch(self):
        raw=json.dumps({'items':[{'text':'မင်္ဂလာပါ။','language':'my'}]})
        with patch.object(main,'_gemini_text',return_value='Hello.'):
            data=self.resolve(raw=raw)
        self.assertEqual(data['items'][0]['text'],'Hello.')

    def test_disabled_preview_roundtrip(self):
        data=self.resolve('Hello.',raw='{"enabled":false}')
        self.assertEqual(self.resolve('Hello.',raw=json.dumps(data)),data)

    def test_long_unspaced_script(self):
        data=self.resolve('က'*150,language='my')
        self.assertGreater(len(data['items']),1)
        self.assertEqual(''.join(i['text'] for i in data['items']),'က'*150)

    def test_preview_roundtrip(self):
        client=TestClient(main.app)
        response=client.post('/preview-captions',data={'script':'One. Two.','duration':4,'caption_language':'en'})
        self.assertEqual(response.status_code,200)
        self.assertEqual(self.resolve('One. Two.',raw=json.dumps(response.json()),duration=4),response.json())
        self.assertEqual(client.post('/preview-captions',data={'duration':4,'caption_language':'fr'}).status_code,422)


class ExportTests(unittest.TestCase):
    def setUp(self):
        self.client=TestClient(main.app)
        image=io.BytesIO(); Image.new('RGB',(160,90),'navy').save(image,'PNG')
        self.image=image.getvalue(); self.audio=audio_bytes()

    def test_real_upload_export_ignores_all_voice_controls_and_cleans_up(self):
        captured=[]; workdirs=[]
        def verify_mp4(path,duration):
            if shutil.which('ffprobe'):
                return main._verify_mp4(path,duration)
            # CI sandbox may lack ffprobe; still decode the actual output streams.
            clip=main.VideoFileClip(path)
            try:
                self.assertIsNotNone(clip.audio)
                self.assertAlmostEqual(clip.duration,duration,delta=.15)
                self.assertEqual(clip.get_frame(0).shape[:2],(90,160))
            finally: clip.close()
        prepare=main._prepare_ffmpeg_overlays
        def overlays(raw,*args,**kwargs):
            captured.append(json.loads(raw)); workdirs.append(args[3])
            return prepare(raw,*args,**kwargs)
        with patch.object(main,'_render_dimensions',return_value=(160,90)), patch.object(main,'_atempo_audio',wraps=main._atempo_audio) as tempo, patch.object(main,'_verify_mp4',side_effect=verify_mp4) as verify, patch.object(main,'_prepare_ffmpeg_overlays',side_effect=overlays):
            response=self.client.post('/generate',data={'script':'Hello world.','caption_language':'en','speed':'2','volume':'0','pitch':'99','audio_overrides':'[{"index":0,"speed":2,"volume":0}]'},files={'audio':('voice.wav',self.audio,'audio/wav'),'visual':('image.png',self.image,'image/png')})
        self.assertEqual(response.status_code,200,response.text if response.status_code!=200 else '')
        self.assertIn(b'ftyp',response.content[:32])
        self.assertEqual(len(tempo.call_args_list),1)
        self.assertEqual(tempo.call_args.args[2:],(1.0,1.0))
        verify.assert_called_once()
        preview=self.client.post('/preview-captions',data={'script':'Hello world.','caption_language':'en','duration':captured[0]['items'][-1]['end']}).json()
        self.assertEqual(captured[0],preview)
        self.assertTrue(all(not os.path.exists(path) for path in workdirs))

    def test_multiple_uploads_transcription_and_failure_cleanup(self):
        transcription=AsyncMock(return_value={'transcript':'Real transcript.'})
        directories=[]
        original=main.tempfile.mkdtemp
        def tempdir(*args,**kwargs):
            path=original(*args,**kwargs); directories.append(path); return path
        with patch.object(main,'_transcribe_audio_bytes',transcription), patch.object(main.tempfile,'mkdtemp',side_effect=tempdir), patch.object(main,'_render_visual_segments',side_effect=RuntimeError('test render failure')), patch.object(main,'_resolve_captions',wraps=main._resolve_captions) as resolve:
            response=self.client.post('/generate',data={'caption_language':'en','assemblyai_api_key':'test-key'},files=[('audios',('a.wav',self.audio,'audio/wav')),('audios',('b.wav',self.audio,'audio/wav')),('visual',('image.png',self.image,'image/png'))])
        self.assertEqual(response.status_code,500)
        transcription.assert_awaited_once()
        self.assertEqual(resolve.call_args.args[1],'Real transcript.')
        self.assertTrue(all(not os.path.exists(path) for path in directories))

    def test_auto_keeps_voice_settings_and_script_captions(self):
        saved=[]
        class FakeTTS:
            def __init__(inner,*args,**kwargs): saved.append((args,kwargs))
            async def save(inner,path):
                with open(path,'wb') as handle: handle.write(audio_bytes(2))
        def render(*args):
            with open(args[2],'wb') as handle: handle.write(b'fake mp4')
        with patch.object(main.edge_tts,'Communicate',FakeTTS), patch.object(main,'_atempo_audio',wraps=main._atempo_audio) as tempo, patch.object(main,'_auto_images_from_gemini',return_value=['image']), patch.object(main,'_render_auto_video',side_effect=render) as renderer:
            response=self.client.post('/generate-auto',data={'mode':'script','content':'Real narration.','caption_language':'en','speed':2,'volume':0.5,'pitch':10})
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(saved[0][1]['pitch'],'+10Hz')
        self.assertEqual(tempo.call_args.args[2:],(2,0.5))
        captions=json.loads(renderer.call_args.args[6])
        self.assertEqual(captions['items'][0]['text'],'Real narration.')
        self.assertAlmostEqual(captions['items'][-1]['end'],1,delta=.15)


if __name__=='__main__': unittest.main()
