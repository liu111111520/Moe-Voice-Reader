const audio = document.querySelector('#audio');
const play = document.querySelector('#play');
const progress = document.querySelector('#progress');
const currentTime = document.querySelector('#current-time');
const duration = document.querySelector('#duration');
const caption = document.querySelector('#caption');
const status = document.querySelector('#status');
const cueList = document.querySelector('#cue-list');

let cues = [];
let currentCue = -1;

function formatTime(seconds) {
  const whole = Math.floor(seconds);
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, '0')}`;
}

function showStatus(text) {
  status.textContent = text;
  status.hidden = false;
}

function update() {
  const position = audio.currentTime;
  progress.value = position;
  progress.setAttribute('aria-valuetext', formatTime(position));
  currentTime.textContent = formatTime(position);
  play.textContent = audio.paused ? (audio.ended ? '重播' : '播放') : '暂停';

  const atEnd = audio.ended || position >= cues.at(-1)?.end;
  const index = atEnd ? cues.length - 1 : cues.findIndex(cue => position >= cue.start && position < cue.end);
  if (index === currentCue) return;
  cueList.children[currentCue]?.firstElementChild.removeAttribute('aria-current');
  currentCue = index;
  if (index < 0) return;
  caption.textContent = cues[index].text;
  cueList.children[index].firstElementChild.setAttribute('aria-current', 'true');
}

function updateDuration() {
  if (!Number.isFinite(audio.duration)) return;
  progress.max = audio.duration;
  progress.disabled = false;
  duration.textContent = formatTime(audio.duration);
  update();
}

play.addEventListener('click', async () => {
  if (!audio.paused) {
    audio.pause();
    return;
  }
  if (audio.ended) audio.currentTime = 0;
  try {
    await audio.play();
  } catch {
    showStatus('暂时无法播放，请刷新网页后重试。');
  }
});

progress.addEventListener('input', () => {
  audio.currentTime = Number(progress.value);
  update();
});

for (const event of ['timeupdate', 'seeking', 'play', 'pause', 'ended']) {
  audio.addEventListener(event, update);
}
audio.addEventListener('loadedmetadata', updateDuration);
audio.addEventListener('durationchange', updateDuration);
audio.addEventListener('error', () => showStatus('试听音频加载失败，请刷新网页后重试。'));
audio.hidden = true;
document.querySelector('#controls').hidden = false;
updateDuration();

try {
  const response = await fetch('media/captions.json');
  if (!response.ok) throw new Error('Subtitle request failed');
  cues = await response.json();
  for (const cue of cues) {
    const item = document.createElement('li');
    const button = document.createElement('button');
    const time = document.createElement('time');
    const text = document.createElement('span');
    button.type = 'button';
    button.className = 'cue';
    time.textContent = formatTime(cue.start);
    text.textContent = cue.text;
    button.append(time, text);
    button.addEventListener('click', () => {
      audio.currentTime = cue.start;
      update();
    });
    item.append(button);
    cueList.append(item);
  }
  document.querySelector('#transcript').hidden = false;
  update();
} catch {
  showStatus('字幕加载失败，仍可播放音频。');
}
