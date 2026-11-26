'use strict';

const feedbackCard = {
  mount(screen, feedback) {
    const content = screen.querySelector('.feedback-content');
    const coach = content.querySelector('#feedback-coach');
    const choices = screen.querySelector('.coach-topics');
    const topics = ['expression', 'response', 'perspective', 'nextOptions']
      .map(key => ({ key, label: t(`feedback.${key}`), title: t(`feedback.${key}Title`) }))
      .filter(({ key }) => typeof feedback?.[key] === 'string' && feedback[key].trim());

    coach.innerHTML = `
      <div class="coach-stage" aria-hidden="true">
        ${speakingCharacter.sprite()}
      </div>
      <div class="coach-bubble">
        <div class="coach-byline">${t('coach')}</div>
        <div class="coach-message" aria-live="polite" aria-atomic="true">
          <h2></h2>
          <p></p>
        </div>
      </div>`;
    choices.hidden = topics.length < 2;
    choices.innerHTML = choices.hidden ? '' : topics.map(({ label }) =>
      `<button type="button" aria-pressed="false">${label}</button>`).join('');

    const sprite = coach.querySelector('.coach-sprite');
    const bubble = coach.querySelector('.coach-bubble');
    const message = bubble.querySelector('.coach-message');
    const heading = message.querySelector('h2');
    const body = message.querySelector('p');
    if (!topics.length) {
      heading.textContent = t('feedback.empty');
      return;
    }

    const buttons = [...choices.querySelectorAll('button')];

    function selectTopic(index) {
      const topic = topics[index];
      heading.textContent = topic.title;
      body.textContent = feedback[topic.key];
      buttons.forEach((button, i) => button.setAttribute('aria-pressed', String(i === index)));
      const offset = bubble.getBoundingClientRect().top - content.getBoundingClientRect().top;
      if (offset < 0) content.scrollTop += offset;
      speakingCharacter.play(sprite, message);
    }

    buttons.forEach((button, index) => button.addEventListener('click', () => selectTopic(index)));
    selectTopic(0);
  },
};
