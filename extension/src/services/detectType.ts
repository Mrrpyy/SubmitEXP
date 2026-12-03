// Detect assessments from the title and the actual Canvas resource.
export type SubmissionType = 'assignment' | 'quiz' | 'test' | 'exam';
export type CanvasResourceType = 'assignment' | 'quiz';
export type TypeDetection = {
  type: SubmissionType;
  reason: string;
};
const EXAM_WORDS = /\b(?:exams?|examinations?|mid[- ]?terms?)\b/i;
const FINAL_WORD = /\bfinal\b/i;
const TEST_WORDS = /\btests?\b/i;
const QUIZ_WORDS = /\b(?:quiz|quizzes)\b/i;
const PRACTICE_WORDS = /\b(?:practice|sample|mock|review|study guide|preparation|prep)\b/i;
// Assignment deliverables that discuss assessments are not assessments themselves.
const DELIVERABLE = /\b(?:exam(?:ination)?s?|mid[- ]?terms?|final|tests?|quiz(?:zes)?)\b\s*(?:#?\d+\s*)?[-:.)–—]*\s*(?:projects?|papers?|reports?|essays?|presentations?|drafts?|reflections?|portfolios?|proposals?|corrections?|wrappers?|cases?|plans?|suites?|banks?|reviews?|labs?|questions?|preparations?|prep)\b/i;
const WORK_TITLE = /\b(?:homework|problem set|worksheets?|retrospectives?|write|create|implement|design|develop|debug|document|analyze|prepare|complete)\b/i;
const TEST_TOPIC = /\b(?:software|integration|regression|automated|manual|acceptance|performance|system|functional|unit)\s+tests?\b(?!\s*#?\d+\b)|\b(?:software|unit|integration|regression|automated|manual|system|functional|acceptance|performance)\s+testing\b|\btest[- ]driven\b/i;
// Only use quiz-specific lines when the URL is unavailable. Ignore navigation links.
export function isQuizPage(ocrText: string): boolean {
  return /\bquizzes\s*[>»›]+\s*\S/i.test(ocrText) ||
    /(?:^|\n)\s*(?:quiz instructions|attempt history|take the quiz)\b/i.test(ocrText) ||
    (/(?:^|\n)\s*time limit\s*:?\s*\d+/i.test(ocrText) &&
      /(?:^|\n)\s*allowed attempts\s*:?\s*\d+/i.test(ocrText));
}
// A sidebar link to Honorlock is not evidence that this quiz is proctored.
const PROCTORED = /(?:\b(?:quiz|test|exam|assessment)\b[^\n.]{0,100}\b(?:requires?|uses?|must use)\b[^\n.]{0,80}\b(?:lockdown browser|respondus|honorlock|proctorio|proctoru|proctoring)\b|\b(?:quiz|test|exam|assessment)\s+(?:is\s+)?proctored\b)/i;
function matchedWord(pattern: RegExp, text: string): string | null {
  return text.match(pattern)?.[0] ?? null;
}

export function detectSubmissionType(title: string | null, ocrText: string,
    resourceType?: CanvasResourceType): TypeDetection {
  const quizPage = resourceType ? resourceType === 'quiz' : isQuizPage(ocrText);
  const name = title ?? '';
  const fallback: SubmissionType = quizPage ? 'quiz' : 'assignment';
  if (PRACTICE_WORDS.test(name) || DELIVERABLE.test(name) || WORK_TITLE.test(name) || TEST_TOPIC.test(name)) {
    return { type: fallback, reason: 'title describes coursework or practice, not a graded test or exam' };
  }
  const examWord = matchedWord(EXAM_WORDS, name);
  if (examWord) return { type: 'exam', reason: `title contains "${examWord}"` };
  const finalWord = matchedWord(FINAL_WORD, name);
  if (finalWord && quizPage) return { type: 'exam', reason: `title contains "${finalWord}" on a quiz page` };
  const testWord = matchedWord(TEST_WORDS, name);
  if (testWord) return { type: 'test', reason: `title contains "${testWord}"` };
  const quizWord = matchedWord(QUIZ_WORDS, name);
  if (quizWord) return { type: 'quiz', reason: `title contains "${quizWord}"` };
  if (quizPage && PROCTORED.test(ocrText)) return { type: 'test', reason: 'quiz instructions explicitly require proctoring' };
  if (quizPage) return { type: 'quiz', reason: 'Canvas quiz resource or quiz-specific details' };
  return { type: 'assignment', reason: 'no graded assessment identified in the assignment title' };
}
