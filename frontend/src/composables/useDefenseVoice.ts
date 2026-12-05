import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { defenseApi, type VoiceStatus } from '@/api/defense'

interface SpeechRecognitionAlternativeLike {
  transcript: string
}

interface SpeechRecognitionResultLike {
  [index: number]: SpeechRecognitionAlternativeLike
  length: number
}

interface SpeechRecognitionEventLike {
  results: ArrayLike<SpeechRecognitionResultLike>
}

interface SpeechRecognitionErrorEventLike {
  error: string
  message?: string
}

interface SpeechRecognitionLike {
  lang: string
  interimResults: boolean
  continuous: boolean
  maxAlternatives: number
  onstart: (() => void) | null
  onresult: ((event: SpeechRecognitionEventLike) => void) | null
  onerror: ((event: SpeechRecognitionErrorEventLike) => void) | null
  onend: (() => void) | null
  start(): void
  stop(): void
  abort(): void
}

type SpeechRecognitionCtor = new () => SpeechRecognitionLike

interface UseDefenseVoiceOptions {
  onTranscript: (text: string) => void
}

function getSpeechRecognitionCtor(): SpeechRecognitionCtor | undefined {
  const w = window as Window & {
    SpeechRecognition?: SpeechRecognitionCtor
    webkitSpeechRecognition?: SpeechRecognitionCtor
  }
  return w.SpeechRecognition ?? w.webkitSpeechRecognition
}

function markdownToSpeech(markdown: string): string {
  return markdown
    .replace(/```[\s\S]*?```/g, ' ')
    .replace(/`([^`]+)`/g, '$1')
    .replace(/!\[[^\]]*\]\([^)]*\)/g, ' ')
    .replace(/\[([^\]]+)\]\([^)]*\)/g, '$1')
    .replace(/[#>*_~\-]+/g, ' ')
    .replace(/\s+/g, ' ')
    .trim()
    .slice(0, 2000)
}

function apiErrorMessage(err: unknown, fallback: string): string {
  const e = err as { response?: { data?: { detail?: string } } }
  return e.response?.data?.detail ?? fallback
}

export function useDefenseVoice(options: UseDefenseVoiceOptions) {
  const status = ref<VoiceStatus | null>(null)
  const statusLoaded = ref(false)
  const isRecording = ref(false)
  const isTranscribing = ref(false)
  const isSpeaking = ref(false)
  const error = ref('')

  const savedAutoSpeak = typeof localStorage !== 'undefined'
    ? localStorage.getItem('defense-auto-speak')
    : null
  const autoSpeak = ref(savedAutoSpeak !== '0')

  const browserAsrSupported = typeof window !== 'undefined' && !!getSpeechRecognitionCtor()
  const browserTtsSupported = typeof window !== 'undefined' && 'speechSynthesis' in window
  const canRecord = typeof navigator !== 'undefined'
    && !!navigator.mediaDevices?.getUserMedia
    && typeof MediaRecorder !== 'undefined'

  const asrMode = computed<'cloud' | 'browser' | 'none'>(() => {
    if (status.value?.asr && canRecord) return 'cloud'
    return browserAsrSupported ? 'browser' : 'none'
  })
  const ttsMode = computed<'cloud' | 'browser' | 'none'>(() => {
    if (status.value?.tts) return 'cloud'
    return browserTtsSupported ? 'browser' : 'none'
  })
  const supported = computed(() => asrMode.value !== 'none')
  const ttsSupported = computed(() => ttsMode.value !== 'none')
  const busy = computed(() => isRecording.value || isTranscribing.value)

  let recorder: MediaRecorder | null = null
  let mediaStream: MediaStream | null = null
  let chunks: BlobPart[] = []
  let recorderMime = ''
  let recognition: SpeechRecognitionLike | null = null
  let audioEl: HTMLAudioElement | null = null
  let audioUrl: string | null = null
  let speechToken = 0
  let disposed = false

  watch(autoSpeak, (value) => {
    localStorage.setItem('defense-auto-speak', value ? '1' : '0')
    if (!value) stopSpeaking()
  })

  function cleanupStream() {
    mediaStream?.getTracks().forEach(track => track.stop())
    mediaStream = null
  }

  function cleanupAudio() {
    if (audioUrl) {
      URL.revokeObjectURL(audioUrl)
      audioUrl = null
    }
    audioEl = null
  }

  function pickMimeType(): string {
    const candidates = [
      'audio/webm;codecs=opus',
      'audio/webm',
      'audio/mp4',
      'audio/ogg;codecs=opus',
    ]
    return candidates.find(type => MediaRecorder.isTypeSupported(type)) ?? ''
  }

  async function uploadRecording() {
    if (disposed) return
    if (!chunks.length) {
      error.value = '没有录到声音，请重试'
      return
    }

    const mime = recorderMime.split(';')[0] || 'audio/webm'
    const blob = new Blob(chunks, { type: mime })
    chunks = []

    if (blob.size < 512) {
      error.value = '录音太短，请重试'
      return
    }

    isTranscribing.value = true
    try {
      const { data } = await defenseApi.voiceAsr(blob)
      const text = data.text?.trim()
      if (!text) {
        error.value = '没有识别到文字，请重试'
        return
      }
      options.onTranscript(text)
    } catch (err) {
      error.value = apiErrorMessage(err, '语音识别失败，请重试')
    } finally {
      isTranscribing.value = false
    }
  }

  async function startCloudRecording() {
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === 'undefined') {
      error.value = '当前浏览器不支持录音，请用 Chrome/Edge'
      return
    }

    try {
      mediaStream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
      })
      chunks = []
      recorderMime = pickMimeType()
      recorder = recorderMime
        ? new MediaRecorder(mediaStream, { mimeType: recorderMime })
        : new MediaRecorder(mediaStream)

      recorder.ondataavailable = (event) => {
        if (event.data.size > 0) chunks.push(event.data)
      }
      recorder.onerror = () => {
        error.value = '录音失败，请检查麦克风'
        isRecording.value = false
        cleanupStream()
      }
      recorder.onstop = () => {
        cleanupStream()
        void uploadRecording()
      }

      recorder.start()
      isRecording.value = true
    } catch (err) {
      cleanupStream()
      error.value = '无法访问麦克风，请检查浏览器权限'
      console.warn('start recording failed', err)
    }
  }

  function stopCloudRecording() {
    if (recorder && recorder.state !== 'inactive') {
      recorder.stop()
    } else {
      cleanupStream()
    }
    isRecording.value = false
  }

  function startBrowserRecognition() {
    const Ctor = getSpeechRecognitionCtor()
    if (!Ctor) {
      error.value = '当前浏览器不支持语音识别，请用 Chrome/Edge 或配置云端 ASR'
      return
    }

    const rec = new Ctor()
    recognition = rec
    rec.lang = 'zh-CN'
    rec.interimResults = false
    rec.continuous = false
    rec.maxAlternatives = 1

    let gotResult = false
    rec.onstart = () => {
      isRecording.value = true
    }
    rec.onresult = (event) => {
      let text = ''
      for (let i = 0; i < event.results.length; i += 1) {
        text += event.results[i][0]?.transcript ?? ''
      }
      text = text.trim()
      if (text) {
        gotResult = true
        options.onTranscript(text)
      }
    }
    rec.onerror = (event) => {
      if (event.error === 'aborted') return
      if (event.error === 'not-allowed') {
        error.value = '麦克风权限被拒绝，请在浏览器里允许'
      } else if (event.error === 'no-speech') {
        error.value = '没有听到声音，请重试'
      } else {
        error.value = '语音识别失败，请重试'
      }
    }
    rec.onend = () => {
      isRecording.value = false
      recognition = null
      if (!gotResult && !error.value) error.value = '没有识别到内容，请重试'
    }

    try {
      rec.start()
    } catch (err) {
      recognition = null
      isRecording.value = false
      error.value = '语音识别启动失败，请重试'
      console.warn('start recognition failed', err)
    }
  }

  function stopBrowserRecognition() {
    recognition?.stop()
    recognition = null
    isRecording.value = false
  }

  async function start() {
    if (busy.value) return
    error.value = ''
    stopSpeaking()

    if (asrMode.value === 'cloud') {
      await startCloudRecording()
    } else if (asrMode.value === 'browser') {
      startBrowserRecognition()
    } else {
      error.value = '当前浏览器不支持语音识别，请用 Chrome/Edge 或配置云端 ASR'
    }
  }

  function stop() {
    if (asrMode.value === 'cloud') {
      stopCloudRecording()
    } else {
      stopBrowserRecognition()
    }
  }

  async function toggle() {
    if (isRecording.value) {
      stop()
    } else {
      await start()
    }
  }

  function speakBrowser(text: string, token: number) {
    if (!('speechSynthesis' in window) || token !== speechToken) return
    window.speechSynthesis.cancel()
    const utterance = new SpeechSynthesisUtterance(text)
    utterance.lang = 'zh-CN'
    utterance.rate = 1
    utterance.onend = () => {
      if (token === speechToken) isSpeaking.value = false
    }
    utterance.onerror = () => {
      if (token === speechToken) isSpeaking.value = false
    }
    isSpeaking.value = true
    window.speechSynthesis.speak(utterance)
  }

  async function speak(markdown: string) {
    if (!autoSpeak.value) return
    const text = markdownToSpeech(markdown)
    if (!text) return

    stopSpeaking()
    const token = speechToken

    if (ttsMode.value === 'cloud') {
      isSpeaking.value = true
      try {
        const { data } = await defenseApi.voiceTts(text)
        if (token !== speechToken) return
        const url = URL.createObjectURL(data)
        audioUrl = url
        const audio = new Audio(url)
        audioEl = audio
        audio.onended = () => {
          if (token !== speechToken) return
          isSpeaking.value = false
          cleanupAudio()
        }
        audio.onerror = () => {
          if (token !== speechToken) return
          cleanupAudio()
          isSpeaking.value = false
          speakBrowser(text, token)
        }
        await audio.play()
        if (token !== speechToken) {
          audio.pause()
          cleanupAudio()
        }
      } catch {
        if (token !== speechToken) return
        cleanupAudio()
        isSpeaking.value = false
        speakBrowser(text, token)
      }
    } else if (ttsMode.value === 'browser') {
      speakBrowser(text, token)
    }
  }

  function stopSpeaking() {
    speechToken += 1
    if (audioEl) {
      audioEl.pause()
      audioEl.src = ''
    }
    cleanupAudio()
    if ('speechSynthesis' in window) window.speechSynthesis.cancel()
    isSpeaking.value = false
  }

  async function loadStatus() {
    try {
      const { data } = await defenseApi.voiceStatus()
      status.value = data
    } catch {
      status.value = { asr: false, tts: false, max_audio_mb: 10, max_tts_chars: 2000 }
    } finally {
      statusLoaded.value = true
    }
  }

  onBeforeUnmount(() => {
    disposed = true
    if (recorder && recorder.state !== 'inactive') recorder.stop()
    cleanupStream()
    recognition?.abort()
    recognition = null
    stopSpeaking()
  })

  return {
    status,
    statusLoaded,
    isRecording,
    isTranscribing,
    isSpeaking,
    error,
    autoSpeak,
    asrMode,
    ttsMode,
    supported,
    ttsSupported,
    busy,
    loadStatus,
    start,
    stop,
    toggle,
    speak,
    stopSpeaking,
  }
}
