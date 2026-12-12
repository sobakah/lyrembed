// The login page of server mode with lyrembed's own password (no proxy in
// front). The password goes as JSON, like every POST to lyrembed; the answer
// sets the session cookie, and the page itself is at "/".
import { tr } from '/static/i18n.js';

const form = document.getElementById('login');
const message = document.getElementById('message');

form.addEventListener('submit', async (event) => {
  event.preventDefault();
  message.hidden = true;
  let response;
  try {
    response = await fetch('/api/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ password: document.getElementById('password').value }),
    });
  } catch {
    message.textContent = tr("lyrembed doesn't answer.");
    message.hidden = false;
    return;
  }
  if (response.ok) {
    location.replace('/');
    return;
  }
  const answer = await response.json().catch(() => ({}));
  message.textContent = answer.error || tr("Logging in didn't work ({status}).", { status: response.status });
  message.hidden = false;
});
