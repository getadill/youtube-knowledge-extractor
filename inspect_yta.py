import inspect
from youtube_transcript_api import YouTubeTranscriptApi
print('YouTubeTranscriptApi =', YouTubeTranscriptApi)
print('module =', getattr(YouTubeTranscriptApi, '__module__', None))
print('attrs =', [name for name in dir(YouTubeTranscriptApi) if 'transcript' in name.lower() or 'video' in name.lower()])
print('signature =', inspect.signature(YouTubeTranscriptApi))
