'use strict';

const checkboxes = [...document.querySelectorAll('.checklist input')];
const progress = document.getElementById('check-progress');
const copyButton = document.getElementById('copy-brief');
const statusText = document.getElementById('copy-status');

function updateProgress() {
  const checked = checkboxes.filter(item => item.checked).length;
  progress.textContent = checked === checkboxes.length
    ? `${checked} of ${checkboxes.length} checked · Your song is ready for the next call.`
    : `${checked} of ${checkboxes.length} checked`;
}

checkboxes.forEach(box => box.addEventListener('change', updateProgress));
window.addEventListener('pageshow', updateProgress);
updateProgress();
progress.hidden = false;

copyButton.addEventListener('click', async () => {
  const brief = document.getElementById('song-brief');
  try {
    await navigator.clipboard.writeText(brief.value);
    statusText.textContent = 'Copied! Save it in your notes or send it to Ina & Len.';
  } catch {
    brief.focus();
    brief.select();
    statusText.textContent = 'Your brief is selected. Press Ctrl+C (or ⌘C) to copy.';
  }
});
statusText.textContent = 'Fill it in here, or copy it first.';
copyButton.hidden = false;
