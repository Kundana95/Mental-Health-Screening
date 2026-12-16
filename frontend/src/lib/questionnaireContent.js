/** Shared wording and answer options for the existing depression assessment. */
export const PHQ9_QUESTIONS = Object.freeze([
  'Little interest or pleasure in doing things',
  'Feeling down, depressed, or hopeless',
  'Trouble falling or staying asleep, or sleeping too much',
  'Feeling tired or having little energy',
  'Poor appetite or overeating',
  'Feeling bad about yourself — or that you are a failure or have let yourself or your family down',
  'Trouble concentrating on things, such as reading the newspaper or watching television',
  'Moving or speaking so slowly that other people could have noticed? Or the opposite — being so fidgety or restless that you have been moving around a lot more than usual',
  'Thoughts that you would be better off dead, or of hurting yourself in some way',
]);

export const GAD7_QUESTIONS = Object.freeze([
  'Feeling nervous, anxious or on edge',
  'Not being able to stop or control worrying',
  'Worrying too much about different things',
  'Trouble relaxing',
  'Being so restless that it is hard to sit still',
  'Becoming easily annoyed or irritable',
  'Feeling afraid as if something awful might happen',
]);

export const SCORED_CHOICES = Object.freeze([
  { label: 'Not at all', score: 0 },
  { label: 'Several days', score: 1 },
  { label: 'More than half the days', score: 2 },
  { label: 'Nearly every day', score: 3 },
]);

export const CONTEXT_QUESTIONS = Object.freeze([
  { key: 'age_group', label: 'What is your age group?', choices: ['Under 18', '18–24', '25–34', '35–44', '45 and above', 'Prefer not to say'] },
  { key: 'current_status', label: 'What is your current status?', choices: ['Student', 'Employed', 'Self-employed', 'Unemployed', 'Other', 'Prefer not to say'] },
  { key: 'sleep_duration', label: 'On average, how many hours do you sleep per night?', choices: ['Less than 5 hours', '5–6 hours', '7–8 hours', 'More than 8 hours', 'My sleep schedule varies considerably'] },
  { key: 'sleep_quality', label: 'How would you describe your sleep quality?', choices: ['Very good', 'Good', 'Fair', 'Poor', 'Very poor'] },
  { key: 'stress_level', label: 'How would you rate your current stress level?', choices: ['Very low', 'Low', 'Moderate', 'High', 'Very high'] },
  { key: 'physical_activity', label: 'How often do you engage in physical activity for at least 30 minutes?', choices: ['Never', '1–2 days per week', '3–4 days per week', '5 or more days per week'] },
  { key: 'tobacco_use', label: 'Do you currently use tobacco or nicotine products?', choices: ['No', 'Occasionally', 'Daily', 'Prefer not to say'] },
  { key: 'alcohol_frequency', label: 'How often do you consume alcohol?', choices: ['Never', 'Less than once a month', '1–3 times a month', '1–2 times a week', '3 or more times a week', 'Prefer not to say'] },
  { key: 'emotional_support', label: 'How often do you feel you have someone you can turn to for emotional support?', choices: ['Always', 'Often', 'Sometimes', 'Rarely', 'Never', 'Prefer not to say'] },
]);
