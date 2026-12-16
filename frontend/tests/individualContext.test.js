import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';
import { ANXIETY_QUESTIONS } from '../src/lib/anxiety.js';
import { BIPOLAR_QUESTIONS } from '../src/lib/bipolar.js';
import { ALL_IN_ONE_CONTEXT_QUESTIONS, INDIVIDUAL_CONTEXT_QUESTIONS, validateAllInOneContext, validateIndividualContext } from '../src/lib/individualContext.js';

test('each standalone model module gets five optional context prompts separate from its model inputs', () => {
  for (const [module, questions] of Object.entries(INDIVIDUAL_CONTEXT_QUESTIONS)) {
    assert.equal(questions.length, 5, module);
    assert.ok(questions.every(question => question.label && question.choices.length >= 4));
  }
  const anxietyContext = INDIVIDUAL_CONTEXT_QUESTIONS.academic_anxiety.map(question => question.label.toLowerCase());
  assert.ok(anxietyContext.every(label => !ANXIETY_QUESTIONS.some(question => label === question.trim().toLowerCase())));
  assert.ok(!INDIVIDUAL_CONTEXT_QUESTIONS.bipolar.some(question => /sadness|euphoric|sleep|mood swing|concentration|optimism/i.test(question.label)));
  assert.equal(validateIndividualContext('bipolar', {}), '');
  assert.ok(validateIndividualContext('bipolar', { challenge: 'not an offered choice' }));
  assert.ok(validateIndividualContext('bipolar', { unexpected: 'value' }));
  assert.ok(validateIndividualContext('bipolar', { anything_else: 'x'.repeat(1001) }));
});

test('All-in-One context is optional and its answer choices remain distinct and validated', () => {
  assert.equal(ALL_IN_ONE_CONTEXT_QUESTIONS.length, 3);
  assert.equal(validateAllInOneContext({}), '');
  assert.equal(validateAllInOneContext({ assessment_reason: ALL_IN_ONE_CONTEXT_QUESTIONS[0].choices[0] }), '');
  assert.ok(validateAllInOneContext({ assessment_reason: 'not offered' }));
  assert.ok(validateAllInOneContext({ unexpected: 'value' }));
});

test('all affected pages visibly separate optional personal context from scored/model inputs', async () => {
  const pages = await Promise.all(['AnxietyAssessment.jsx', 'BipolarAssessment.jsx', 'SchizophreniaAssessment.jsx', 'UnifiedAssessment.jsx']
    .map(name => readFile(new URL(`../src/pages/${name}`, import.meta.url), 'utf8')));
  assert.ok(pages.every(page => page.includes('<IndividualContextForm')));
  const component = await readFile(new URL('../src/components/IndividualContextForm.jsx', import.meta.url), 'utf8');
  assert.match(component, /optional/i);
  assert.match(component, /do not change the model input/i);
  assert.match(component, /Anything else you would like the report to consider/);
});
