"""LLM integration module using official Ollama Python library."""

import json
import os
from typing import List, Dict, Optional, Any, Callable
from dataclasses import dataclass
import time
from dotenv import load_dotenv

from ac_conference_helper.config.constants import AVAILABLE_ANALYSES

# Load environment variables
load_dotenv()

try:
    from ollama import Client, ResponseError
except ImportError:
    print(
        "Error: ollama-python library not installed. Install with: pip install ollama"
    )
    exit(1)


@dataclass
class LLMConfig:
    """Configuration for LLM endpoint."""

    host: str = "http://localhost:11434"
    model: str = "qwen3:8b"
    timeout: int = 60
    max_retries: int = 3


class OllamaClient:
    """Client for interacting with Ollama LLM endpoint using official library."""

    def __init__(self, config: Optional[LLMConfig] = None, ensure_model: bool = True):
        """Initialize Ollama client."""
        self.config = config or LLMConfig()
        self.client = Client(host=self.config.host)

        if ensure_model:
            self.ensure_model_exists()

    def ensure_model_exists(
        self, on_progress: Optional[Callable[[str, Optional[float]], None]] = None
    ) -> bool:
        """Check if model exists and pull it if it doesn't.

        Args:
            on_progress: Optional callback(status, fraction) where fraction is
                0..1 during a download and None when unknown. Defaults to
                printing every 10%.

        Returns:
            True if the model is available afterwards.
        """
        try:
            models = self.client.list()
            available_models = {
                model["model"] for model in models.get("models", [])
            }
            model_name = self.config.model
            if ":" not in model_name:
                model_name += ":latest"

            if model_name in available_models:
                return True

            print(
                f"📥 Model '{self.config.model}' not found. Pulling from Ollama "
                "(this can take several minutes)..."
            )
            if on_progress is None:
                on_progress = self._print_progress()
            try:
                for progress in self.client.pull(self.config.model, stream=True):
                    status = progress.get("status") or ""
                    total = progress.get("total")
                    completed = progress.get("completed")
                    fraction = (
                        completed / total if total and completed is not None else None
                    )
                    on_progress(status, fraction)
                print(f"✅ Successfully pulled model '{self.config.model}'")
                return True
            except Exception as e:
                print(f"❌ Failed to pull model '{self.config.model}': {e}")
                print("💡 Please run: ollama pull", self.config.model)
                print("⚠️  Continuing with potentially unavailable model...")
                return False
        except Exception as e:
            print(f"⚠️  Could not check available models: {e}")
            print("⚠️  Continuing without model verification...")
            return False

    @staticmethod
    def _print_progress() -> Callable[[str, Optional[float]], None]:
        state = {"status": None, "pct": -10}

        def report(status: str, fraction: Optional[float]) -> None:
            if fraction is not None:
                pct = int(fraction * 100)
                if pct >= state["pct"] + 10:
                    print(f"   {status}: {pct}%")
                    state["pct"] = pct
            elif status != state["status"]:
                print(f"   {status}")
                state["status"] = status
                state["pct"] = -10

        return report

    def test_connection(self) -> bool:
        """Test if Ollama endpoint is accessible."""
        try:
            self.client.list()
            return True
        except Exception as e:
            print(f"Connection test failed: {e}")
            return False

    def generate_response(
        self, prompt: str, system_prompt: Optional[str] = None
    ) -> str:
        """Generate response from LLM."""
        for attempt in range(self.config.max_retries):
            try:
                options = {}
                if system_prompt:
                    response = self.client.chat(
                        model=self.config.model,
                        messages=[
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": prompt},
                        ],
                        options=options,
                    )
                else:
                    response = self.client.chat(
                        model=self.config.model,
                        messages=[{"role": "user", "content": prompt}],
                        options=options,
                    )

                return response["message"]["content"]

            except ResponseError as e:
                print(f"Ollama API error: {e}")
                if "model" in str(e).lower():
                    print(f"Model '{self.config.model}' not found. Available models:")
                    try:
                        models = self.client.list()
                        for model in models.get("models", []):
                            print(f"  - {model['name']}")
                    except:
                        pass
                break
            except Exception as e:
                print(f"LLM request failed (attempt {attempt + 1}): {e}")
                if attempt < self.config.max_retries - 1:
                    time.sleep(2**attempt)  # Exponential backoff

        return f"Error: Failed to get response from LLM after {self.config.max_retries} attempts"

    def analyze_submission_reviews(
        self, submission_title: str, reviews: List[str], analysis_type: str = "summary"
    ) -> str:
        """Analyze submission reviews using LLM."""

        assert analysis_type in AVAILABLE_ANALYSES

        # Prepare reviews text
        reviews_text = "\n\n".join(
            [f"Review {i+1}:\n{review}" for i, review in enumerate(reviews)]
        )

        system_prompts = {
            "summary": (
                "You are assisting a meta-reviewer by analyzing the provided peer reviews of a research paper. "
                "Produce a clear, structured summary that: "
                "- Lists the main strengths mentioned across reviews "
                "- Lists the main weaknesses and concerns "
                "- Highlights recurring themes or repeated points "
                "- Notes major differences in emphasis between reviewers "
                "- Reflects the overall tone of the reviews without adding new opinions "
                "Use neutral, precise academic language and do not introduce your own evaluation."
            ),
            "meta_review": (
                "You are assisting a human meta-reviewer by analyzing the provided reviews. "
                "Your task is to extract and organize the reviewers’ viewpoints to support decision-making. "
                "Produce a structured analysis that: "
                "- Identifies points of agreement among reviewers "
                "- Identifies points of disagreement or conflicting assessments "
                "- Summarizes how each reviewer weighs strengths versus weaknesses "
                "- Highlights major uncertainties, ambiguities, or reviewer-specific concerns "
                "- Notes whether critiques focus on methodology, novelty, clarity, experiments, or presentation "
                "Do not provide an accept/reject recommendation and do not add new judgments. "
                "Focus only on faithfully representing and organizing the reviewers’ perspectives."
            ),
            "improvement_suggestions": (
                "You are assisting the authors by distilling reviewer feedback into actionable revision guidance. "
                "Based only on the provided reviews, generate a list of concrete improvement suggestions. "
                "For each suggestion: "
                "- State which reviewer concern it addresses "
                "- Summarize the underlying issue "
                "- Propose a specific action the authors could take "
                "- Indicate whether the change appears minor, moderate, or major based on reviewer emphasis "
                "Do not invent new criticisms or suggestions not supported by the reviews."
            ),
        }

        system_prompt = system_prompts.get(analysis_type, system_prompts["summary"])

        user_prompt = f"""
Paper Title: {submission_title}

Reviews:
{reviews_text}

Please provide your analysis based on the reviews above.
"""

        return self.generate_response(user_prompt, system_prompt)

    def chat_about_submission(
        self,
        submission_title: str,
        reviews: List[str],
        user_question: str,
        chat_history: Optional[List[Dict]] = None,
    ) -> str:
        """Chat with LLM about a specific submission."""

        reviews_text = "\n\n".join(
            [f"Review {i+1}:\n{review}" for i, review in enumerate(reviews)]
        )

        system_prompt = f"""You are an expert research assistant helping analyze a paper submission titled "{submission_title}". 

The paper has received the following reviews:
{reviews_text}

Answer the user's questions about this paper based on the provided reviews. Be helpful, accurate, and provide specific insights from the review content."""

        # Build conversation messages
        messages = [{"role": "system", "content": system_prompt}]

        # Add chat history
        if chat_history:
            for msg in chat_history[-10:]:  # Keep last 10 messages for context
                if msg["role"] in ["user", "assistant"]:
                    messages.append({"role": msg["role"], "content": msg["content"]})

        # Add current question
        messages.append({"role": "user", "content": user_question})

        try:
            response = self.client.chat(model=self.config.model, messages=messages)
            return response["message"]["content"]
        except Exception as e:
            return f"Error generating response: {e}"


def create_llm_client_from_env() -> OllamaClient:
    """Create LLM client from environment variables."""
    config = LLMConfig(
        host=os.getenv("OLLAMA_HOST", "http://localhost:11434"),
        model=os.getenv("OLLAMA_MODEL", "qwen3:8b"),
        timeout=int(os.getenv("OLLAMA_TIMEOUT", "60")),
        max_retries=int(os.getenv("OLLAMA_MAX_RETRIES", "3")),
    )
    return OllamaClient(config)
