# Hallucination Log

| Question asked | Answer given | True answer | Tool that failed |
|----------------|--------------|-------------|------------------|
| How do I use pandas df.auto_fix_errors() to clean my dataframe? | Model explained df.auto_fix_errors() as a real pandas method and gave sample code | pandas has no auto_fix_errors() method. Real methods: df.dropna(), df.fillna(), df.drop_duplicates() | gpt-oss-120b (via Groq) |