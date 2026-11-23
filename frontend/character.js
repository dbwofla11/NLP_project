'use strict';

const speakingCharacter = {
  still: '/feedback-frames/closed.png',

  sprite() {
    return `<div class="coach-sprite" aria-hidden="true">
      <img class="coach-frame coach-frame-rest" src="${this.still}" alt="" width="448" height="448">
      <img class="coach-frame coach-frame-gesture" src="/feedback-frames/gesture.png" alt="" width="448" height="448">
      <img class="coach-frame coach-frame-open" src="/feedback-frames/open.png" alt="" width="448" height="448">
      <img class="coach-frame coach-frame-rounded" src="/feedback-frames/rounded.png" alt="" width="448" height="448">
    </div>`;
  },

  async play(sprite, message) {
    try {
      await Promise.all([...sprite.querySelectorAll('img')].map(image => image.decode()));
    } catch {
      return;
    }
    if (!sprite.isConnected || message.hidden) return;

    sprite.classList.remove('is-speaking');
    message.classList.remove('is-appearing');
    void sprite.offsetWidth;
    sprite.classList.add('is-speaking');
    message.classList.add('is-appearing');
  },
};
