"""
Email intent and priority classifier using LLM.

Uses structured output to categorize emails into predefined intents and priorities.
"""

from __future__ import annotations

import logging
from datetime import datetime

from pydantic import BaseModel, Field

from config import settings
from prompts.loader import load_prompt
from schemas.models import EmailIntent, EmailMessage, Priority

logger = logging.getLogger(__name__)


class ClassificationResponse(BaseModel):
    """Structured output for email classification."""

    intent: EmailIntent = Field(description="The primary intent of the email.")
    priority: Priority = Field(description="The urgency level of the email.")
    reasoning: str = Field(description="Brief explanation for the classification.")
    extracted_date: str | None = Field(default=None, description="ISO date (YYYY-MM-DD) if a meeting is requested.")
    extracted_time: str | None = Field(default=None, description="Time (HH:MM) if a meeting is requested.")


class EmailClassifier:
    """
    Classifies emails using an LLM (OpenAI or Ollama) for high accuracy.
    """

    def __init__(self, model: str | None = None):
        # model overrides settings.llm_model — useful for testing with a different model
        provider = settings.llm_provider.lower()
        model_name = model or settings.llm_model

        logger.info(f"[Classifier] Initializing with provider={provider}, model={model_name}")

        if provider == "openai":
            from langchain_openai import ChatOpenAI
            self.llm = ChatOpenAI(model=model_name, temperature=0)
        elif provider == "ollama":
            from langchain_ollama import ChatOllama
            self.llm = ChatOllama(model=model_name, temperature=0)
        else:
            raise ValueError(f"Unsupported LLM provider: {provider}")

        # Bind the structured output schema
        self.structured_llm = self.llm.with_structured_output(ClassificationResponse)

    def classify(self, email: EmailMessage) -> tuple[EmailIntent, Priority, str, str | None, str | None]:
        """
        Classify an email and return (intent, priority, reasoning, extracted_date, extracted_time).

        Args:
            email: The email message to classify.

        Returns:
            Tuple of (EmailIntent, Priority, reasoning, extracted_date, extracted_time).
        """
        now = datetime.now()
        system_prompt = load_prompt("classifier")["system"].format(
            now=now.strftime("%A, %Y-%m-%d %H:%M")
        )

        user_content = f"Subject: {email.subject}\nFrom: {email.sender}\n\nBody:\n{email.body}"

        try:
            logger.info(f"[Classifier] Analyzing email: {email.subject[:50]}...")
            response = self.structured_llm.invoke([
                ("system", system_prompt),
                ("human", user_content)
            ])
            
            logger.info(
                f"[Classifier] result: intent={response.intent}, "
                f"priority={response.priority}, "
                f"extracted_date={response.extracted_date}, "
                f"extracted_time={response.extracted_time}"
            )
            return response.intent, response.priority, response.reasoning, response.extracted_date, response.extracted_time

        except Exception as e:
            logger.error(f"[Classifier] LLM classification failed: {e}")
            # Fallback to safe defaults on error
            return EmailIntent.INFORMATIONAL, Priority.P2_MEDIUM, f"Classification failed: {e}", None, None
