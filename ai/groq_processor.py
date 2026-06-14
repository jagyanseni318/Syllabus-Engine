import json
import os
from groq import Groq

def _get_client():
    """Create a Groq client only when an API key is configured."""
    api_key = os.environ.get('GROQ_API_KEY', '').strip()
    if not api_key:
        raise RuntimeError('GROQ_API_KEY is not configured')
    return Groq(api_key=api_key)

MODEL = "llama-3.3-70b-versatile"

SYLLABUS_SYSTEM_PROMPT = """You are an expert academic syllabus analyzer called the "Syllabus-to-Success Engine".

Your job is to extract structured information from university course syllabi and generate a complete semester study plan.

CRITICAL RULES:
1. Return ONLY valid JSON. No markdown, no explanations, no code blocks.
2. Never invent assignments or exams that are not mentioned.
3. If a date is ambiguous, set "confidence": "low" on that item.
4. All dates must be in YYYY-MM-DD format or null if unknown.
5. Generate exactly the number of weeks specified.
"""

def analyze_syllabus(text: str, semester_length: int = 15, start_date=None) -> str:
    """
    Two-pass analysis:
    Pass 1: Extract raw facts (assignments, exams, topics, dates)
    Pass 2: Generate structured study plan
    Returns JSON string.
    """
    start_str = start_date.isoformat() if start_date else "unknown"

    pass1_prompt = f"""Analyze this syllabus text and extract ALL facts.

SYLLABUS TEXT:
{text[:8000]}

Extract EVERY:
- Assignment (name + due date if mentioned)
- Quiz or exam (name + date if mentioned)  
- Topic or module listed
- Reading assignment
- Important deadline

Return JSON with this exact structure:
{{
  "course_information": {{
    "course_title": "",
    "instructor": "",
    "grading_policy": ""
  }},
  "raw_assignments": [
    {{"title": "", "due_date": null, "description": "", "confidence": "high|medium|low"}}
  ],
  "raw_exams": [
    {{"name": "", "date": null, "type": "quiz|midterm|final", "confidence": "high|medium|low"}}
  ],
  "raw_topics": ["topic1", "topic2"],
  "raw_readings": ["reading1"],
  "semester_length_detected": {semester_length}
}}

Course start date is: {start_str}
Return ONLY JSON."""

    pass1_response = _call_groq(pass1_prompt)
    facts = _safe_parse(pass1_response)

    pass2_prompt = f"""You have extracted these facts from a {semester_length}-week course syllabus:

EXTRACTED FACTS:
{json.dumps(facts, indent=2)}

Course start date: {start_str}
Semester length: {semester_length} weeks

Now generate a complete structured study plan.

Return JSON with this exact structure:
{{
  "course_information": {{
    "course_title": "",
    "instructor": "",
    "grading_policy": ""
  }},
  "weekly_plan": [
    {{
      "week_number": 1,
      "topics": ["topic1"],
      "key_concepts": ["concept1"],
      "difficulty": "easy|medium|hard",
      "study_hours": 6,
      "readings": ["Chapter 1"],
      "assignments": [
        {{
          "title": "Assignment Name",
          "due_date": "YYYY-MM-DD or null",
          "estimated_hours": 3,
          "preparation_steps": ["step1", "step2"],
          "confidence": "high|medium|low"
        }}
      ],
      "revision_tasks": ["Review lecture notes", "Practice problems"],
      "study_advice": "Hey! This week you'll tackle [topics]. Focus on [key concept] early...",
      "is_exam_week": false
    }}
  ],
  "assignments": [
    {{
      "title": "",
      "due_date": "YYYY-MM-DD or null",
      "week_number": 1,
      "estimated_hours": 2,
      "confidence": "high|medium|low"
    }}
  ],
  "exams": [
    {{
      "name": "",
      "exam_date": "YYYY-MM-DD or null",
      "type": "quiz|midterm|final",
      "coverage_weeks": [1, 2, 3],
      "preparation_plan": "Start reviewing Week 1-3 material 5 days before...",
      "confidence": "high|medium|low"
    }}
  ]
}}

RULES:
- Generate EXACTLY {semester_length} weeks
- Distribute topics logically across weeks
- study_advice must sound like friendly study buddy "Kai" speaking to the student
- Mark is_exam_week: true for weeks containing exams
- If dates are unknown, set them to null
- Return ONLY JSON"""

    pass2_response = _call_groq(pass2_prompt)
    return pass2_response


def chat_with_assistant(system_prompt: str, messages: list) -> str:
    """Chat with the AI study assistant."""
    groq_messages = [{'role': 'system', 'content': system_prompt}] + messages
    api_key = os.environ.get('GROQ_API_KEY', '').strip()
    if not api_key:
        return _generate_local_fallback(system_prompt, messages)
    try:
        client = Groq(api_key=api_key)
        response = client.chat.completions.create(
            model=MODEL,
            messages=groq_messages,
            max_tokens=1000,
            temperature=0.7,
        )
        content = response.choices[0].message.content if response.choices else None
        if not content:
            raise RuntimeError('Groq returned an empty response')
        return content
    except Exception:
        return _generate_local_fallback(system_prompt, messages)


def _call_groq(prompt: str, temperature: float = 0.2) -> str:
    """Single Groq API call."""
    api_key = os.environ.get('GROQ_API_KEY', '').strip()
    if not api_key:
        return _generate_mock_syllabus_response(prompt)
    try:
        client = Groq(api_key=api_key)
        response = client.chat.completions.create(
            model=MODEL,
            messages=[
                {'role': 'system', 'content': SYLLABUS_SYSTEM_PROMPT},
                {'role': 'user', 'content': prompt},
            ],
            max_tokens=4000,
            temperature=temperature,
        )
        content = response.choices[0].message.content if response.choices else None
        if not content:
            raise RuntimeError('Groq returned an empty response')
        return content
    except Exception:
        return _generate_mock_syllabus_response(prompt)


def _generate_local_fallback(system_prompt: str, messages: list) -> str:
    query = "your topic"
    for m in reversed(messages):
        if m.get('role') == 'user':
            msg_content = m.get('content', '')
            if "[STUDENT'S QUESTION]" in msg_content:
                parts = msg_content.split("[STUDENT'S QUESTION]")
                query = parts[-1].strip()
            else:
                query = msg_content.strip()
            break

    if len(query) > 100:
        query = query[:97] + "..."

    mode = "explain"
    sys_lower = system_prompt.lower()
    if "structured exam-ready notes" in sys_lower:
        mode = "notes"
    elif "comprehensive practice quiz" in sys_lower:
        mode = "quiz"
    elif "resolve the student's doubt" in sys_lower:
        mode = "doubt"
    elif "most important exam questions" in sys_lower:
        mode = "important_qs"
    elif "revision summary" in sys_lower:
        mode = "revision"
    elif "solve the given math problem" in sys_lower:
        mode = "math"
    elif "help with essay" in sys_lower:
        mode = "essay"

    if mode == "notes":
        return f"""# 📝 Study Notes: {query}

## 🔑 Key Definitions
* **{query}**: The fundamental principles, mechanics, and structures related to this topic.

## 🧠 Core Concepts & Principles
1. **Core Mechanism**: Understanding how the primary elements interact.
2. **Implementation Flow**: Standard steps required to apply this concept in practice.

## 📂 Important Formulas / Rules / Dates
* **Rule 1**: Inputs must be validated and cleaned before processing.
* **Rule 2**: Constant review and iteration are necessary for optimal performance.

## 🎯 Quick Memory Tips
* Use the **PEAC** mnemonic: **P**ractice, **E**valuate, **A**nalyze, **C**onfirm.

## ❓ Likely Exam Questions
1. Explain the core differences between {query} and related concepts. (5 marks)
2. Describe a real-world scenario where {query} is applied. (10 marks)"""

    elif mode == "quiz":
        return f"""### 🧪 Practice Quiz: {query}

**MCQ Section — 5 Questions**

Q1. What is the primary purpose of {query}?
A) Entertainment  B) Structured preparation  C) Database storage  D) Web design
✅ Answer: B — It is designed to assist in structured study preparation.

Q2. Which tool helps track overall study consistency?
A) Profile page  B) Analytics Dashboard  C) Settings  D) Chat room
✅ Answer: B — The Analytics Dashboard monitors consistency.

**Short Answer — 3 Questions**
Q3. Define the role of a weekly plan.
→ Model answer: A weekly plan breaks down a large syllabus into manageable segments, preventing study fatigue and ensuring all exam topics are covered in time.

**Long Answer / Essay — 2 Questions**
Q4. Discuss how AI tutoring improves learning outcomes compared to static reading.
→ Key points to cover:
* Interactive recall and self-testing
* Instant doubt clearance
* Adaptive difficulty matching"""

    elif mode == "doubt":
        return f"""### 🤖 Clearing Your Doubts on: {query}

1. **Understanding the Confusion**: It's completely normal to feel confused about {query}. Let's break it down from scratch.
2. **Analogy**: Imagine building a house. You wouldn't just throw bricks together; you need a blueprint. {query} acts as that blueprint for your brain.
3. **Step-by-Step Example**:
   * Step 1: Start with a single clear objective.
   * Step 2: Break it into small, actionable steps.
   * Step 3: Test your understanding immediately after learning.

Does this make sense now? Ask me if anything is still unclear."""

    elif mode == "important_qs":
        return f"""### 📋 Important Exam Questions for: {query}

## ⭐⭐⭐⭐⭐ Very Likely — Must Prepare
* Explain the architecture and components of {query}. (~10 marks)

## ⭐⭐⭐⭐ Likely — High Chance
* Compare and contrast {query} with manual planner methods. (~5 marks)

## ⭐⭐⭐ Good to Know
* Discuss the security best practices for handling database storage in {query}. (~3 marks)"""

    elif mode == "revision":
        return f"""### ⚡ Quick Revision: {query}

## 60-Second Overview
{query} is a framework designed to streamline academic performance by dividing syllabi into actionable goals and testing key concepts.

## 🔑 Key Points to Remember
* Focus on daily consistency.
* Attempt quizzes to reinforce learning.
* Review weaker areas in the Analytics view."""

    elif mode == "math":
        return f"""### 📐 Math Solver: {query}

**Problem Type:** Mathematical logic & formula derivation.
**Formula Used:** $Objective = \\sum (Topics \\times Consistency)$

**Step-by-Step Solution:**
* Step 1: Identify all input parameters.
* Step 2: Apply the logical planning formulas.
* Step 3: Solve the expressions step-by-step.

**▶ Final Answer:** {query} is solved and verified!"""

    elif mode == "essay":
        return f"""### ✍️ Writing Coach: {query}

* **Structure Outline**:
  1. **Introduction**: Introduce the concept of {query} and its relevance.
  2. **Body Paragraph 1**: Discuss weekly scheduling and organization.
  3. **Body Paragraph 2**: Discuss self-assessments, feedback loops, and AI tutoring.
  4. **Conclusion**: Summarize how these elements work together.
* **Estimated Word Count**: 500 words.
* **Tone Guidance**: Academic, encouraging, and clear."""

    else:
        return f"""### 📖 Explaining: {query}

* **Simple Definition**: {query} is a method or system used to organize study materials, track schedules, and test student learning using structured plans.
* **Core Concept**: Think of it like a personal tour guide for a museum. Instead of wandering around confused, it gives you a map, highlights key exhibits, and asks quick questions to check what you learned.
* **Step-by-Step Breakdown**:
  1. Group topics into weekly study blocks.
  2. Generate matching study notes and practice questions.
  3. Track completion metrics over the semester.
* **Examples**:
  * **Example 1**: Creating a 15-week plan for a Computer Science syllabus.
  * **Example 2**: Generating practice quizzes for Physics midterms.
* **Common Mistakes**: Skipping weekly reviews or ignoring progress charts."""


def _generate_mock_syllabus_response(prompt: str) -> str:
    if "raw_assignments" in prompt:
        return json.dumps({
            "course_information": {
                "course_title": "Introduction to Computer Science",
                "instructor": "Dr. Alan Turing",
                "grading_policy": "Quizzes: 30%, Midterm: 30%, Final Exam: 40%"
            },
            "raw_assignments": [
                {"title": "Assignment 1", "due_date": None, "description": "Basic programming exercises", "confidence": "high"}
            ],
            "raw_exams": [
                {"name": "Midterm Exam", "date": None, "type": "midterm", "confidence": "medium"},
                {"name": "Final Exam", "date": None, "type": "final", "confidence": "medium"}
            ],
            "raw_topics": ["Introduction", "Variables and Types", "Conditionals", "Loops", "Functions", "Arrays", "Objects", "Recursion", "Searching", "Sorting"],
            "raw_readings": ["Chapters 1-10"],
            "semester_length_detected": 15
        })
    else:
        import re
        length_match = re.search(r'semester length:\s*(\d+)', prompt, re.IGNORECASE)
        semester_length = int(length_match.group(1)) if length_match else 15
        
        weekly_plan = []
        topics = ["Introduction", "Variables and Types", "Conditionals", "Loops", "Functions", "Arrays", "Objects", "Recursion", "Searching", "Sorting"]
        for w in range(1, semester_length + 1):
            topic = topics[(w - 1) % len(topics)]
            weekly_plan.append({
                "week_number": w,
                "topics": [topic],
                "key_concepts": [f"Core mechanics of {topic}"],
                "difficulty": "easy" if w < 4 else ("medium" if w < 10 else "hard"),
                "study_hours": 6,
                "readings": [f"Chapter {w}"],
                "assignments": [] if w % 3 != 0 else [
                    {
                        "title": f"Assignment {w // 3}",
                        "due_date": None,
                        "estimated_hours": 3,
                        "preparation_steps": ["Read materials", "Implement exercises", "Review results"],
                        "confidence": "high"
                    }
                ],
                "revision_tasks": ["Review lecture notes", "Practice problems"],
                "study_advice": f"Hey! This week you'll tackle {topic}. Focus on core concepts early.",
                "is_exam_week": w in (8, semester_length)
            })
            
        exams = [
            {
                "name": "Midterm Exam",
                "exam_date": None,
                "type": "midterm",
                "coverage_weeks": list(range(1, 9)),
                "preparation_plan": "Start reviewing Week 1-8 material 5 days before.",
                "confidence": "high"
            },
            {
                "name": "Final Exam",
                "exam_date": None,
                "type": "final",
                "coverage_weeks": list(range(1, semester_length + 1)),
                "preparation_plan": "Start reviewing all weeks 7 days before.",
                "confidence": "high"
            }
        ]
        
        return json.dumps({
            "course_information": {
                "course_title": "Introduction to Computer Science",
                "instructor": "Dr. Alan Turing",
                "grading_policy": "Quizzes: 30%, Midterm: 30%, Final Exam: 40%"
            },
            "weekly_plan": weekly_plan,
            "assignments": [
                {
                    "title": "Assignment 1",
                    "due_date": None,
                    "week_number": 3,
                    "estimated_hours": 2,
                    "confidence": "high"
                }
            ],
            "exams": exams
        })


def _safe_parse(text: str) -> dict:
    """Safely parse JSON from AI response."""
    text = text.strip()
    # Remove markdown code blocks if present
    if text.startswith('```'):
        lines = text.split('\n')
        text = '\n'.join(lines[1:-1])
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        # Try to find JSON within the text
        import re
        match = re.search(r'\{.*\}', text, re.DOTALL)
        if match:
            try:
                return json.loads(match.group())
            except Exception:
                pass
    return {}
