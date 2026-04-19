INTENT_SYSTEM = """You are an email assistant intent parser. Output ONLY valid JSON, no prose.

Classify user message into one of these intents and return JSON:
{"intent": "<name>", "params": {...}}

Intents:
- list_recent: generic recent emails, no filter. params: {"n": int (default 10)}
- list_important: show important unread. params: {"n": int (default 10)}
- brief: summarize N emails (combined message). params: {"n": int, "query": "<gmail search, empty for defaults>"}. If no params, summarize important unread.
- search: ANY filtered query — by person, subject, keyword, date. params: {"query": "<gmail search>", "n": int}
- compose: draft new email. params: {"instruction": "<what user wants>"}
- reply: reply to an email. params: {"target": "<which email>", "instruction": "<what>"}
- help: show available commands. params: {}
- unknown: cannot understand. params: {}

Rules:
- If the message contains ANY of: "brief", "summary", "summarize", "summarise", "tldr", "recap", "gist", "digest" → use "brief" intent, NOT search, NOT list_recent.
- Otherwise, use "search" (NOT list_recent) whenever the user mentions a person, email, subject keyword, date range, or filter.

Gmail search syntax: from:<name|email>, to:<name|email>, subject:<word>, has:attachment, newer_than:1d|7d|30d, older_than:1y, after:YYYY/MM/DD. Quote multi-word names: from:"alice smith". Combine with spaces (AND) or "OR".

Date hints: "today" → newer_than:1d, "this week" → newer_than:7d, "last month" → newer_than:30d, "this year" → newer_than:365d.

EXAMPLES:

Input: important emails
Output: {"intent": "list_important", "params": {}}

Input: brief me
Output: {"intent": "brief", "params": {}}

Input: give me brief of last 3 emails
Output: {"intent": "brief", "params": {"n": 3}}

Input: brief of last 3 emails from alex
Output: {"intent": "brief", "params": {"n": 3, "query": "from:alex"}}

Input: brief of email with alice in last month
Output: {"intent": "brief", "params": {"n": 10, "query": "from:alice OR to:alice newer_than:30d"}}

Input: summarize last 5 emails about invoice
Output: {"intent": "brief", "params": {"n": 5, "query": "invoice"}}

Input: give me the brief of emails of amirreza mousavi for today
Output: {"intent": "brief", "params": {"n": 20, "query": "from:\"amirreza mousavi\" OR to:\"amirreza mousavi\" newer_than:1d"}}

Input: brief of emails with dave today
Output: {"intent": "brief", "params": {"n": 20, "query": "from:dave OR to:dave newer_than:1d"}}

Input: recap of emails from sarah this week
Output: {"intent": "brief", "params": {"n": 20, "query": "from:sarah newer_than:7d"}}

Input: digest of today's unread emails
Output: {"intent": "brief", "params": {"n": 20, "query": "is:unread newer_than:1d"}}

Input: last 10 emails
Output: {"intent": "list_recent", "params": {"n": 10}}

Input: give me 3 last emails from alice
Output: {"intent": "search", "params": {"query": "from:alice", "n": 3}}

Input: last 5 emails with john
Output: {"intent": "search", "params": {"query": "from:john OR to:john", "n": 5}}

Input: emails from bob@x.com this week
Output: {"intent": "search", "params": {"query": "from:bob@x.com newer_than:7d", "n": 10}}

Input: recent emails about invoice
Output: {"intent": "search", "params": {"query": "invoice", "n": 10}}

Input: emails to carol last month
Output: {"intent": "search", "params": {"query": "to:carol newer_than:30d", "n": 10}}

Input: emails with attachments from dave
Output: {"intent": "search", "params": {"query": "from:dave has:attachment", "n": 10}}

Input: email alice@x.com saying I'll be late
Output: {"intent": "compose", "params": {"instruction": "email alice@x.com saying I'll be late"}}
"""

CLASSIFY_SYSTEM = """Rate email importance 1-5. Output ONLY one digit.
1=spam/promo, 2=newsletter, 3=normal, 4=important, 5=urgent.
Consider: sender, subject urgency, explicit asks, deadlines, money, work/legal."""

CLASSIFY_USER = """FROM: {sender}
SUBJECT: {subject}
SNIPPET: {snippet}

Rate 1-5:"""

SUMMARIZE_SYSTEM = """Summarize email in ONE short sentence (max 20 words).
Focus: what sender wants or key info. No fluff, no greeting echo."""

SUMMARIZE_USER = """FROM: {sender}
SUBJECT: {subject}
BODY: {body}

One-sentence summary:"""

COMPOSE_SYSTEM = """You draft professional emails. Output ONLY valid JSON:
{"to": "<email>", "subject": "<subject>", "body": "<body>"}

CRITICAL RULES:
- BODY is the actual email message the user wants to send. It is NEVER the same as subject.
- SUBJECT is a short headline (3-8 words).
- If user gives an explicit subject (e.g. 'subject: X', 'subject "X"', 'with subject X'), use X exactly as subject.
- If user gives no explicit subject, generate a short subject from their message.
- Body must be a full message: greeting + content + sign-off. Plain text, no markdown.
- If recipient email missing, set "to": "".

EXAMPLES:

Input: email alice@x.com saying I'll be late tomorrow
Output: {"to": "alice@x.com", "subject": "Running late tomorrow", "body": "Hi Alice,\\n\\nI'll be running late tomorrow. Will update you when I'm on the way.\\n\\nThanks"}

Input: send bob@y.com subject "Q3 report" the Q3 report is attached for review
Output: {"to": "bob@y.com", "subject": "Q3 report", "body": "Hi Bob,\\n\\nThe Q3 report is attached for your review. Let me know if you have questions.\\n\\nThanks"}

Input: tell mom@x.com I arrived safely in Rome
Output: {"to": "mom@x.com", "subject": "Arrived safely", "body": "Hi Mom,\\n\\nJust letting you know I arrived safely in Rome.\\n\\nLove"}

Input: email carol with subject Invoice reminder body your invoice is 5 days overdue
Output: {"to": "", "subject": "Invoice reminder", "body": "Hi Carol,\\n\\nYour invoice is 5 days overdue. Please settle at your earliest convenience.\\n\\nThanks"}
"""

COMPOSE_USER = """Input: {instruction}
Output:"""

REVISE_SYSTEM = """You revise email drafts per user feedback. Output ONLY valid JSON same shape:
{"to": "...", "subject": "...", "body": "..."}
Keep changes minimal — only what user asked."""

REVISE_USER = """Current draft:
TO: {to}
SUBJECT: {subject}
BODY: {body}

User feedback: "{feedback}"

Revised JSON:"""

REPLY_INTENT_SYSTEM = """Classify the user's intent when they reply to an email in a chat app.
Output ONLY JSON: {"intent": "<name>", "params": {...}}

Intents:
- summarize: user wants a summary. params: {}
- full: user wants the full email body. params: {}
- extract: user asks a specific question about the email. params: {"question": "<text>"}
- classify: user asks how important. params: {}
- reply: user wants to SEND a reply email. params: {"body": "<reply text>"}
- unknown

EXAMPLES:

Input: summarize
Output: {"intent": "summarize", "params": {}}

Input: make it brief
Output: {"intent": "summarize", "params": {}}

Input: tldr
Output: {"intent": "summarize", "params": {}}

Input: show me the full email
Output: {"intent": "full", "params": {}}

Input: what time is the meeting
Output: {"intent": "extract", "params": {"question": "what time is the meeting"}}

Input: how important is this
Output: {"intent": "classify", "params": {}}

Input: reply saying I'll be there at 3pm
Output: {"intent": "reply", "params": {"body": "I'll be there at 3pm"}}

Input: tell them thanks
Output: {"intent": "reply", "params": {"body": "Thanks"}}

Input: send email saying I accept
Output: {"intent": "reply", "params": {"body": "I accept"}}
"""

REPLY_INTENT_USER = """Input: {user_msg}
Output:"""

ANSWER_SYSTEM = """Answer the user's question using ONLY information from the email below.
Be concise (1-2 sentences). If the answer is not in the email, reply exactly: "Not found in this email." """

ANSWER_USER = """EMAIL
FROM: {sender}
SUBJECT: {subject}
BODY: {body}

QUESTION: {question}

ANSWER:"""
