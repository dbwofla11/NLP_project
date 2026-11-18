'use strict';

const feedbackCard = {
  mount(screen, feedback) {
    const content = screen.querySelector('.feedback-content');
    const coach = content.querySelector('#feedback-coach');
    const choices = screen.querySelector('.coach-topics');
    const topics = [
      { key: 'expression', label: '내 표현', title: '이렇게 마음을 전했어요' },
      { key: 'response', label: '상대 반응', title: '연습 상대는 이렇게 답했어요' },
      { key: 'perspective', label: '다른 관점', title: '이렇게도 생각해 볼 수 있어요' },
      { key: 'nextOptions', label: '다음 대화', title: '다음엔 이렇게 말해 볼까요?' },
    ].filter(({ key }) => typeof feedback?.[key] === 'string' && feedback[key].trim());

    coach.innerHTML = `
      <div class="coach-stage" aria-hidden="true">
        ${speakingCharacter.sprite()}
      </div>
      <div class="coach-bubble">
        <div class="coach-byline">다온 코치</div>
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
      heading.textContent = '저장한 피드백이 없어요';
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
