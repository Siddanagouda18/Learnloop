"use strict";

const apiStatus = document.getElementById("api-status");
const pageMessage = document.getElementById("page-message");
const materialForm = document.getElementById("material-form");
const materialTopic = document.getElementById("material-topic");
const materialFile = document.getElementById("material-file");
const studyResults = document.getElementById("study-results");
const sourceDrawer = document.getElementById("source-drawer");
const sourceSummary = document.getElementById("source-summary");
const sourceList = document.getElementById("source-list");
const chatMessages = document.getElementById("chat-messages");
const questionForm = document.getElementById("question-form");
const learnerQuestion = document.getElementById("learner-question");
const followUpSection = document.getElementById("follow-up");
const followUpQuestion = document.getElementById("follow-up-question");
const followUpForm = document.getElementById("follow-up-form");
const followUpAnswer = document.getElementById("follow-up-answer");
const followUpResult = document.getElementById("follow-up-result");
const followUpVerdict = document.getElementById("follow-up-verdict");
const followUpFeedback = document.getElementById("follow-up-feedback");
const followUpCorrectAnswer = document.getElementById("follow-up-correct-answer");
const followUpStatus = document.getElementById("follow-up-status");
const scoreCorrectCount = document.getElementById("score-correct-count");
const scoreWrongCount = document.getElementById("score-wrong-count");
const scoreTotalDisplay = document.getElementById("score-total-display");
const saveCheckScoreButton = document.getElementById("save-check-score");
const resetCheckScoreButton = document.getElementById("reset-check-score");
const lessonForm = document.getElementById("lesson-form");
const lessonList = document.getElementById("lesson-list");
const lessonSelect = document.getElementById("attempt-lesson-id");
const attemptForm = document.getElementById("attempt-form");
const attemptList = document.getElementById("attempt-list");

let activeLessonId = null;
let activeLessonTopic = "";
let activeCheckQuestion = "";
let checkCorrectCount = 0;
let checkWrongCount = 0;
let checkHistory = [];

function setApiStatus(message, state) {
  apiStatus.textContent = message;
  apiStatus.classList.remove("is-connected", "is-error");

  if (state) {
    apiStatus.classList.add(state);
  }
}

function showMessage(message, isError = false) {
  pageMessage.textContent = message;
  pageMessage.classList.toggle("is-error", isError);
}

function setAssistantEnabled(enabled) {
  learnerQuestion.disabled = !enabled;
  questionForm.querySelector("button[type='submit']").disabled = !enabled;
}

async function apiRequest(path, options = {}) {
  const requestOptions = { ...options };
  const isFormData = requestOptions.body instanceof FormData;

  if (requestOptions.body && !isFormData) {
    requestOptions.headers = {
      "Content-Type": "application/json",
      ...requestOptions.headers,
    };
  }

  let response;
  try {
    response = await fetch(path, requestOptions);
  } catch {
    throw new Error("Could not reach LearnLoop. Check that the API server is running.");
  }

  const result = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(result.detail || `The request failed (${response.status}).`);
  }

  return result;
}

function showEmptyState(container, message) {
  const paragraph = document.createElement("p");
  paragraph.className = "empty-state";
  paragraph.textContent = message;
  container.replaceChildren(paragraph);
}

function cleanDisplayText(raw) {
  return String(raw || "")
    .replace(/[\uF000-\uF8FF□■▪▸‣]+/g, " • ")
    .replace(/\s*•\s*/g, " • ")
    .replace(/(?:•\s*){2,}/g, "• ")
    .replace(/\s+/g, " ")
    .replace(/^[•\s]+|[•\s]+$/g, "");
}

function makePreview(text, maxLength = 220) {
  if (text.length <= maxLength) {
    return { preview: text, truncated: false };
  }
  const sliced = text.slice(0, maxLength);
  const lastSpace = sliced.lastIndexOf(" ");
  const cleanCut = lastSpace > 100 ? sliced.slice(0, lastSpace) : sliced;
  return { preview: `${cleanCut}…`, truncated: true };
}

function createCitationItem(citation, index) {
  const item = document.createElement("li");
  item.className = "source-item";

  const header = document.createElement("div");
  header.className = "source-item-header";

  const label = document.createElement("strong");
  label.className = "source-name";

  const pageBadge = document.createElement("span");
  pageBadge.className = "source-page-badge";

  let rawText = "";
  if (typeof citation === "string") {
    label.textContent = `Source ${index + 1}`;
    rawText = citation;
  } else {
    label.textContent = citation.source || citation.filename || `Passage ${index + 1}`;
    if (citation.page) {
      pageBadge.textContent = `Page ${citation.page}`;
    }
    rawText = citation.text || citation.quote || citation.content || "";
  }

  header.append(label);
  if (pageBadge.textContent) {
    header.append(pageBadge);
  }
  item.append(header);

  const cleaned = cleanDisplayText(rawText);
  const { preview, truncated } = makePreview(cleaned, 210);

  const previewText = document.createElement("p");
  previewText.className = "source-preview";
  previewText.textContent = preview;
  item.append(previewText);

  if (truncated) {
    const more = document.createElement("details");
    more.className = "source-more";
    const summary = document.createElement("summary");
    summary.textContent = "Read full excerpt";
    const full = document.createElement("p");
    full.className = "source-full";
    full.textContent = cleaned;
    more.append(summary, full);
    item.append(more);
  }

  return item;
}

function renderSources(container, citations) {
  container.replaceChildren();
  const count = Array.isArray(citations) ? citations.length : 0;

  if (container === sourceList && sourceSummary) {
    sourceSummary.textContent =
      count > 0
        ? `Sources from your document (${count} ${count === 1 ? "passage" : "passages"})`
        : "Sources from your document";
    if (sourceDrawer) {
      sourceDrawer.open = false;
    }
  }

  if (count === 0) {
    const item = document.createElement("li");
    item.textContent = "No source passages were returned.";
    container.append(item);
    return;
  }

  citations.forEach((citation, index) => {
    container.append(createCitationItem(citation, index));
  });
}

function updateScoreboard() {
  const total = checkCorrectCount + checkWrongCount;
  const pct = total > 0 ? Math.round((checkCorrectCount / total) * 100) : 0;
  scoreCorrectCount.textContent = String(checkCorrectCount);
  scoreWrongCount.textContent = String(checkWrongCount);
  scoreTotalDisplay.textContent = total > 0 ? `${checkCorrectCount} / ${total} (${pct}%)` : "0 / 0";
  saveCheckScoreButton.disabled = total === 0 || activeLessonId === null;
  resetCheckScoreButton.disabled = total === 0;
}

function clearFollowUpResult() {
  followUpResult.hidden = true;
  followUpResult.classList.remove("is-correct", "is-incorrect");
  followUpVerdict.textContent = "";
  followUpFeedback.textContent = "";
  followUpCorrectAnswer.textContent = "";
  followUpCorrectAnswer.hidden = true;
  followUpStatus.textContent = "";
}

function resetCheckScore() {
  checkCorrectCount = 0;
  checkWrongCount = 0;
  checkHistory = [];
  updateScoreboard();
  clearFollowUpResult();
}

function showCheckResult(result, userAnswer) {
  const isCorrect = Boolean(result.is_correct);
  followUpResult.hidden = false;
  followUpResult.classList.toggle("is-correct", isCorrect);
  followUpResult.classList.toggle("is-incorrect", !isCorrect);
  followUpVerdict.textContent = isCorrect ? "✓ Correct!" : "✗ Not quite";
  followUpFeedback.textContent =
    result.feedback || (isCorrect ? "Nice work — you got the main idea." : "Good try! Review the correct answer below.");

  const expected = typeof result.correct_answer === "string" ? result.correct_answer.trim() : "";
  if (expected && !isCorrect) {
    followUpCorrectAnswer.textContent = `Expected answer: ${expected}`;
    followUpCorrectAnswer.hidden = false;
  } else if (expected && userAnswer) {
    followUpCorrectAnswer.textContent = `Key takeaway: ${expected}`;
    followUpCorrectAnswer.hidden = false;
  } else {
    followUpCorrectAnswer.textContent = "";
    followUpCorrectAnswer.hidden = true;
  }
}

function showFollowUp(question, { preserveResult = false } = {}) {
  activeCheckQuestion = typeof question === "string" ? question.trim() : "";
  followUpQuestion.textContent = activeCheckQuestion;
  if (!preserveResult) {
    clearFollowUpResult();
  }
  followUpForm.reset();
  followUpSection.hidden = !activeCheckQuestion && followUpResult.hidden;
  updateScoreboard();
}

function appendChatMessage(speaker, text, citations = []) {
  if (chatMessages.querySelector(".empty-state")) {
    chatMessages.replaceChildren();
  }

  const message = document.createElement("article");
  message.className = speaker === "You" ? "chat-message from-user" : "chat-message from-assistant";

  const heading = document.createElement("p");
  heading.className = "chat-speaker";
  heading.textContent = speaker;

  const answer = document.createElement("p");
  answer.className = "chat-text";
  answer.textContent = text;
  message.append(heading, answer);

  if (Array.isArray(citations) && citations.length > 0) {
    const drawer = document.createElement("details");
    drawer.className = "source-drawer chat-sources";

    const citationHeading = document.createElement("summary");
    citationHeading.textContent = `View ${citations.length} source ${citations.length === 1 ? "passage" : "passages"}`;

    const citationList = document.createElement("ol");
    citationList.className = "source-list";
    citations.forEach((citation, index) => {
      citationList.append(createCitationItem(citation, index));
    });
    drawer.append(citationHeading, citationList);
    message.append(drawer);
  }

  chatMessages.append(message);
}

function renderLessons(lessons) {
  lessonList.replaceChildren();

  lessonSelect.replaceChildren(new Option("No linked lesson", ""));
  for (const lesson of lessons) {
    const option = new Option(`${lesson.title} · ${lesson.topic}`, lesson.id);
    lessonSelect.add(option);
  }

  if (lessons.length === 0) {
    showEmptyState(lessonList, "No lessons saved yet. Add your first one above.");
    return;
  }

  for (const lesson of lessons) {
    const card = document.createElement("article");
    card.className = "lesson-card";

    const title = document.createElement("h3");
    title.textContent = lesson.title;

    const meta = document.createElement("p");
    meta.className = "card-meta";
    meta.textContent = `${lesson.topic} · Lesson #${lesson.id}`;

    const details = document.createElement("details");
    const summary = document.createElement("summary");
    summary.textContent = "View study material";

    const content = document.createElement("p");
    content.className = "card-content";
    content.textContent = lesson.content;

    details.append(summary, content);
    card.append(title, meta, details);
    lessonList.append(card);
  }
}

function renderAttempts(attempts) {
  attemptList.replaceChildren();

  if (attempts.length === 0) {
    showEmptyState(attemptList, "No quiz attempts saved yet.");
    return;
  }

  for (const attempt of attempts) {
    const card = document.createElement("article");
    card.className = "attempt-card";

    const title = document.createElement("h3");
    title.textContent = attempt.topic;

    const score = document.createElement("p");
    score.className = "card-meta";
    score.textContent = `${attempt.score} of ${attempt.max_score} points · ${attempt.percentage}%`;

    const date = document.createElement("p");
    date.className = "card-content";
    date.textContent = `Saved ${attempt.created_at}`;

    card.append(title, score, date);
    attemptList.append(card);
  }
}

function renderStudyGuide(result) {
  document.getElementById("study-summary").textContent = result.summary || "";
  document.getElementById("simple-explanation").textContent = result.simple_explanation || "";
  document.getElementById("real-world-example").textContent = result.real_world_example || "";
  renderSources(sourceList, result.citations || []);
  studyResults.hidden = false;
}

async function loadLessons() {
  const lessons = await apiRequest("/lessons");
  renderLessons(lessons);
}

async function loadAttempts() {
  const attempts = await apiRequest("/quiz-attempts?limit=20");
  renderAttempts(attempts);
}

materialForm.addEventListener("submit", async (event) => {
  event.preventDefault();

  const file = materialFile.files[0];
  if (!file) {
    showMessage("Choose a document to study first.", true);
    return;
  }

  const button = document.getElementById("analyze-material");
  button.disabled = true;
  activeLessonId = null;
  setAssistantEnabled(false);
  showMessage("Reading your document and preparing a study guide…");

  const formData = new FormData(materialForm);
  formData.set("topic", materialTopic.value.trim());

  try {
    const result = await apiRequest("/lessons/upload", {
      method: "POST",
      body: formData,
    });

    activeLessonId = result.lesson_id ?? result.id;
    activeLessonTopic = materialTopic.value.trim();
    if (activeLessonId === undefined || activeLessonId === null) {
      throw new Error("The API response did not include a lesson ID.");
    }

    resetCheckScore();
    renderStudyGuide(result.study_guide || result);
    showFollowUp(result.follow_up_question || result.study_guide?.follow_up_question);
    setAssistantEnabled(true);
    chatMessages.replaceChildren();
    appendChatMessage(
      "LearnLoop",
      "I’ve reviewed your material. Ask me about any idea, or try the quick-check question above."
    );
    await loadLessons();
    showMessage("Your study guide is ready. Ask a question whenever you like.");
  } catch (error) {
    showMessage(error.message, true);
  } finally {
    button.disabled = false;
  }
});

questionForm.addEventListener("submit", async (event) => {
  event.preventDefault();

  if (activeLessonId === null) {
    showMessage("Analyze a document before asking a question.", true);
    return;
  }

  const question = learnerQuestion.value.trim();
  if (!question) {
    return;
  }

  const button = questionForm.querySelector("button[type='submit']");
  button.disabled = true;
  appendChatMessage("You", question);
  learnerQuestion.value = "";

  try {
    const result = await apiRequest(`/lessons/${activeLessonId}/ask`, {
      method: "POST",
      body: JSON.stringify({ question }),
    });

    appendChatMessage("LearnLoop", result.answer || "I couldn't find an answer in this material.", result.citations || []);
    if (result.follow_up_question) {
      showFollowUp(result.follow_up_question, { preserveResult: true });
    }
  } catch (error) {
    appendChatMessage("LearnLoop", error.message);
  } finally {
    button.disabled = false;
  }
});

followUpForm.addEventListener("submit", async (event) => {
  event.preventDefault();

  if (activeLessonId === null || !activeCheckQuestion) {
    showMessage("Ask a question or analyze a document to get a quick check.", true);
    return;
  }

  const submittedQuestion = activeCheckQuestion;
  const submittedAnswer = followUpAnswer.value.trim();
  if (!submittedAnswer) {
    return;
  }

  const button = followUpForm.querySelector("button[type='submit']");
  button.disabled = true;
  followUpStatus.textContent = "Checking your answer…";

  try {
    const result = await apiRequest(`/lessons/${activeLessonId}/check`, {
      method: "POST",
      body: JSON.stringify({
        question: submittedQuestion,
        answer: submittedAnswer,
      }),
    });

    const isCorrect = Boolean(result.is_correct);
    if (isCorrect) {
      checkCorrectCount += 1;
    } else {
      checkWrongCount += 1;
    }
    checkHistory.push({
      question: submittedQuestion,
      answer: submittedAnswer,
      is_correct: isCorrect,
      correct_answer: result.correct_answer || "",
    });

    showCheckResult(result, submittedAnswer);
    followUpStatus.textContent = result.follow_up_question
      ? "Next question is ready below!"
      : "Answer graded and counted.";
    if (result.follow_up_question) {
      showFollowUp(result.follow_up_question, { preserveResult: true });
    } else {
      followUpForm.reset();
      updateScoreboard();
    }
  } catch (error) {
    followUpStatus.textContent = error.message;
  } finally {
    button.disabled = false;
  }
});

saveCheckScoreButton.addEventListener("click", async () => {
  const total = checkCorrectCount + checkWrongCount;
  if (total === 0 || activeLessonId === null) {
    return;
  }

  saveCheckScoreButton.disabled = true;
  followUpStatus.textContent = "Saving your score…";

  try {
    await apiRequest("/quiz-attempts", {
      method: "POST",
      body: JSON.stringify({
        topic: activeLessonTopic || "Study quick check",
        score: checkCorrectCount,
        max_score: total,
        lesson_id: activeLessonId,
        questions: checkHistory.map((item) => ({ question: item.question, correct_answer: item.correct_answer })),
        answers: checkHistory.map((item) => ({ answer: item.answer, is_correct: item.is_correct })),
      }),
    });
    await loadAttempts();
    followUpStatus.textContent = `Saved ${checkCorrectCount} / ${total} to Recent attempts!`;
  } catch (error) {
    followUpStatus.textContent = error.message;
  } finally {
    updateScoreboard();
  }
});

resetCheckScoreButton.addEventListener("click", () => {
  resetCheckScore();
  followUpStatus.textContent = "Score reset.";
});

lessonForm.addEventListener("submit", async (event) => {
  event.preventDefault();

  const button = lessonForm.querySelector("button[type='submit']");
  button.disabled = true;
  showMessage("Saving your lesson…");

  const lesson = {
    title: document.getElementById("lesson-title").value.trim(),
    topic: document.getElementById("lesson-topic").value.trim(),
    content: document.getElementById("lesson-content").value.trim(),
  };

  try {
    await apiRequest("/lessons", {
      method: "POST",
      body: JSON.stringify(lesson),
    });
    lessonForm.reset();
    await loadLessons();
    showMessage("Lesson saved. Nice work!");
  } catch (error) {
    showMessage(error.message, true);
  } finally {
    button.disabled = false;
  }
});

attemptForm.addEventListener("submit", async (event) => {
  event.preventDefault();

  const button = attemptForm.querySelector("button[type='submit']");
  button.disabled = true;
  showMessage("Saving your progress…");

  const lessonId = lessonSelect.value;
  const attempt = {
    topic: document.getElementById("attempt-topic").value.trim(),
    score: Number(document.getElementById("attempt-score").value),
    max_score: Number(document.getElementById("attempt-max-score").value),
  };

  if (lessonId) {
    attempt.lesson_id = Number(lessonId);
  }

  try {
    await apiRequest("/quiz-attempts", {
      method: "POST",
      body: JSON.stringify(attempt),
    });
    attemptForm.reset();
    await loadAttempts();
    showMessage("Progress saved. Keep it up!");
  } catch (error) {
    showMessage(error.message, true);
  } finally {
    button.disabled = false;
  }
});

async function startPage() {
  setAssistantEnabled(false);
  setApiStatus("Connecting to your study space…");

  try {
    const health = await apiRequest("/health");
    const ai = health.ai;
    if (ai && ai.configured) {
      setApiStatus(`Connected · ${ai.provider} (${ai.model})`, "is-connected");
    } else if (ai && !ai.configured) {
      setApiStatus(`Add ${ai.provider.toUpperCase()}_API_KEY in .env`, "is-error");
      showMessage(ai.message, true);
    } else {
      setApiStatus("Connected to LearnLoop", "is-connected");
    }
    await Promise.all([loadLessons(), loadAttempts()]);
  } catch (error) {
    setApiStatus("API connection issue", "is-error");
    showMessage(error.message, true);
  }
}

startPage();