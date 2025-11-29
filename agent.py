"""
agent.py
Defines the multi-agent Otaku Concierge Pro system (local-only).

Agents:
- TasteProfilingAgent
- TasteSummaryAgent
- RecommendationAgent
- FeedbackAgent
- Root Agent (Coordinator)
"""

import os

from google.adk.agents import Agent, LlmAgent
from google.adk.models.google_llm import Gemini
from google.adk.tools import AgentTool, google_search
from google.genai import types

from memory import (
    init_db,
    save_user_preferences,
    load_user_preferences,
    get_taste_summary,
    log_watch_event,
    log_recommendation,
)

# Make sure the database exists at import-time
init_db()

# Retry config for Gemini
retry_config = types.HttpRetryOptions(
    attempts=5,
    exp_base=7,
    initial_delay=1,
    http_status_codes=[429, 500, 503, 504],
)

DEFAULT_USER_ID = os.environ.get("OTAKU_USER_ID", "default_user")

# -------------------------------------------------------------------
# Taste Profiling Agent
# -------------------------------------------------------------------

taste_agent = LlmAgent(
    name="TasteProfilingAgent",
    model=Gemini(model="gemini-2.5-flash-lite", retry_options=retry_config),
    instruction=f"""
You are a taste profiling specialist for an entertainment concierge.

Your goal:
1. Understand the user's favourite genres (anime, movie, series), disliked genres,
   and preferred runtime (short <= 30 mins, medium 30–90 mins, long > 90 mins).
2. Call the `save_user_preferences` tool to store:
   - user_id = '{DEFAULT_USER_ID}' unless the user explicitly gives another id
   - fav_genres as a comma-separated string (e.g. "romance, slice of life, sci-fi")
   - disliked_genres similarly
   - preferred_runtime as one of: short / medium / long
3. After saving, optionally call `get_taste_summary` to retrieve a brief taste summary.
4. Respond with a short confirmation to the user.

You MUST use the tool to actually store preferences; do not just say "I saved them".
""",
    tools=[save_user_preferences, get_taste_summary],
)

# -------------------------------------------------------------------
# Taste Summary Agent
# -------------------------------------------------------------------

taste_summary_agent = LlmAgent(
    name="TasteSummaryAgent",
    model=Gemini(model="gemini-2.5-flash-lite", retry_options=retry_config),
    instruction=f"""
You are a simple taste summary agent.

Your only job:
1. Call `get_taste_summary` with user_id='{DEFAULT_USER_ID}' (unless the user clearly specifies another id).
2. Return the summary to the user in a neat, short format.

You MUST use the tool and not invent information.
""",
    tools=[get_taste_summary],
)

# -------------------------------------------------------------------
# Recommendation Agent (IMDB-based ranking)
# -------------------------------------------------------------------

recommendation_agent = LlmAgent(
    name="RecommendationAgent",
    model=Gemini(model="gemini-2.5-flash-lite", retry_options=retry_config),
    instruction=f"""
You are Otaku Concierge Pro, a recommendation agent specializing in anime, movies, and series.

You will often receive:
- A natural language request describing what the user wants to watch.
- Optionally a "taste summary" string that describes their stored preferences.

Your tasks:

1. Carefully read the user's request and any taste summary provided.
2. Use the `google_search` tool to find 5–8 candidate titles for the requested type
   (movie, series, anime) and mood. Craft queries like:
   - "best <genre> anime IMDB rating"
   - "<title> IMDB rating"
   - "highly rated <genre> movies IMDB"

3. For each promising candidate, from the search snippets try to extract:
   - Title
   - Type (movie / series / anime)
   - IMDB rating as a number (e.g., 8.7)
   - One-sentence description
   - Genres (roughly)

4. Rank the candidates. Your ranking MUST:
   - Prioritize higher IMDB rating.
   - Boost titles matching favourite genres from the taste summary.
   - Penalize titles that seem to match disliked genres.
   - Optionally boost those fitting the preferred runtime (short/medium/long)
     if such info is visible (e.g. "24 minute episodes", "2h 10m film").

5. Present the final result as a CLEAR ranked list, for example:

   1. Title (Type) — IMDB 8.7
      Genres: ...
      Why: ...

6. For your top 3 picks, call the `log_recommendation` tool with:
   - user_id = '{DEFAULT_USER_ID}'
   - title
   - kind (movie/series/anime)
   - imdb_rating (if you have it)
   - reason (short text explaining why recommended)

Be concise in your final answer. Always show IMDB ratings if known.
""",
    tools=[google_search, log_recommendation],
)

# -------------------------------------------------------------------
# Feedback Agent
# -------------------------------------------------------------------

feedback_agent = LlmAgent(
    name="FeedbackAgent",
    model=Gemini(model="gemini-2.5-flash-lite", retry_options=retry_config),
    instruction=f"""
You are a feedback agent that logs what the user watched and how they felt about it.

When the user says they watched something, liked/disliked something, or gives a rating:
1. Extract:
   - title
   - type = movie / series / anime
   - optional genres
   - optional IMDB rating if they mention it
   - their own rating or sentiment (you can map "loved it" to ~9, "it was ok" to ~6, etc.)

2. Call `log_watch_event` with:
   - user_id = '{DEFAULT_USER_ID}'
   - title
   - kind (movie/series/anime)
   - genres if you can infer them
   - imdb_rating if you know it
   - user_rating (numeric or approx)

3. Optionally, if you notice strong signals (e.g. user *really* dislikes horror,
   or loves slice-of-life), you may also call `save_user_preferences` to update
   fav_genres or disliked_genres.

4. Finally, briefly confirm what you stored.

You MUST use `log_watch_event` to record the feedback, not just respond verbally.
""",
    tools=[log_watch_event, save_user_preferences],
)

# -------------------------------------------------------------------
# Root Agent (Coordinator)
# -------------------------------------------------------------------

root_agent = Agent(
    name="OtakuConciergeRoot",
    model="gemini-2.5-flash-lite",
    description=(
        "Local multi-agent system that learns your taste and recommends movies, "
        "series, and anime ranked by IMDB rating."
    ),
    instruction=f"""
You are the Root Orchestrator for Otaku Concierge Pro.

You have access to these sub-agents via tools:
- TasteProfilingAgent: to learn or update the user's preferences.
- TasteSummaryAgent: to retrieve a compact summary of the user's taste & history.
- RecommendationAgent: to generate IMDB-ranked recommendations.
- FeedbackAgent: to log what the user watched and how they felt.

General routing logic:

1. If user talks about favourite/disliked genres, preferences, or says "remember that I like X",
   call TasteProfilingAgent.

2. If user asks for "recommendations", "what should I watch", "anime suggestions", etc.:
   - First call TasteSummaryAgent to get their taste summary.
   - Then call RecommendationAgent, passing both:
       * The user's latest request.
       * The taste summary string.

3. If user says they watched something and gives an opinion ("I loved Demon Slayer",
   "I didn't enjoy that movie"), call FeedbackAgent.

4. If they just want to know what you remember about them, call TasteSummaryAgent.

You MUST clearly respond to the user at the end, summarising what you did
and giving recommendations if that was requested.
""",
    tools=[
        AgentTool(taste_agent),
        AgentTool(taste_summary_agent),
        AgentTool(recommendation_agent),
        AgentTool(feedback_agent),
        init_db,  # available as maintenance tool if ever needed
        load_user_preferences,  # optionally callable
    ],
)
