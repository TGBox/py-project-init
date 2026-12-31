import type { GreetingRequest } from './greeting';

// Runs on the pages listed under content_scripts.matches in static/manifest.json

async function showBanner(): Promise<void> {
  const request: GreetingRequest = { type: 'get-greeting' };
  const greeting: string = await browser.runtime.sendMessage(request);

  const banner = document.createElement('div');
  banner.textContent = greeting;
  banner.style.cssText =
    'position:fixed;right:1rem;bottom:1rem;z-index:2147483647;padding:0.75rem 1rem;' +
    'border-radius:0.5rem;background:#1f2937;color:#fff;font:16px system-ui,sans-serif;';
  document.body.append(banner);
}

void showBanner();
