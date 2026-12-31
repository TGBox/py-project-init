import { DEFAULT_GREETING } from './greeting';

const input = document.querySelector<HTMLInputElement>('#greeting')!;
const status = document.querySelector('#status')!;

async function loadOptions(): Promise<void> {
  const { greeting } = await browser.storage.local.get('greeting');
  input.placeholder = DEFAULT_GREETING;
  input.value = typeof greeting === 'string' ? greeting : '';
}

async function saveOptions(): Promise<void> {
  await browser.storage.local.set({ greeting: input.value });
  status.textContent = 'Gespeichert.';
}

document.querySelector('#options-form')!.addEventListener('submit', (event) => {
  event.preventDefault();
  void saveOptions();
});

void loadOptions();
