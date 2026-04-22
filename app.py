import logging
import os
from typing import Any

import chainlit as cl
from azure.ai.agents import AgentsClient
from azure.identity import DefaultAzureCredential
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Disable verbose connection logs
logger = logging.getLogger("azure.core.pipeline.policies.http_logging_policy")
logger.setLevel(logging.WARNING)

AGENT_ID = os.getenv("AGENT_ID")
PROJECT_ENDPOINT = (
	os.getenv("PROJECT_ENDPOINT")
	or os.getenv("AZURE_AI_PROJECT_ENDPOINT")
	or os.getenv("PROJECT_ENDPOINT_STRING")
)


def _resolve_project_endpoint() -> str:
	"""Return the Azure AI Foundry project endpoint."""
	if PROJECT_ENDPOINT:
		return PROJECT_ENDPOINT

	raise ValueError(
		"Missing Foundry project endpoint. Set PROJECT_ENDPOINT to a value like "
		"'https://<resource>.services.ai.azure.com/api/projects/<project-name>'."
	)


def _require_agent_id() -> str:
	if not AGENT_ID:
		raise ValueError("Missing AGENT_ID environment variable.")
	return AGENT_ID


def _format_run_error(run: Any) -> str:
	last_error = getattr(run, "last_error", None)
	if not last_error:
		return "Run failed without a detailed error payload."

	if isinstance(last_error, dict):
		code = last_error.get("code")
		message = last_error.get("message")
		if code and message:
			return f"{code}: {message}"
		if message:
			return str(message)

	return str(last_error)

# Create an instance of the AgentsClient for Azure AI Foundry agent runtime operations.
agents_client = AgentsClient(
	endpoint=_resolve_project_endpoint(),
	credential=DefaultAzureCredential(),
)

# Chainlit setup
@cl.on_chat_start
async def on_chat_start():
	# Create a thread for the agent
	if not cl.user_session.get("thread_id"):
		thread = agents_client.threads.create()
		cl.user_session.set("thread_id", thread.id)
		print(f"New Thread ID: {thread.id}")

@cl.on_message
async def on_message(message: cl.Message):
	thread_id = cl.user_session.get("thread_id")

	try:
		if not thread_id:
			thread = agents_client.threads.create()
			thread_id = thread.id
			cl.user_session.set("thread_id", thread_id)

		msg = await cl.Message(content="thinking...", author="agent").send()

		agents_client.messages.create(
			thread_id=thread_id,
			role="user",
			content=message.content,
		)

		run = agents_client.runs.create_and_process(
			thread_id=thread_id,
			agent_id=_require_agent_id(),
		)
		print(f"Run finished with status: {run.status}")

		if run.status == "failed":
			raise RuntimeError(_format_run_error(run))

		last_msg = agents_client.messages.get_last_message_text_by_role(
			thread_id=thread_id,
			role="assistant",
		)
		if not last_msg:
			raise RuntimeError("No response from the agent.")

		msg.content = last_msg.text.value
		await msg.update()

	except Exception as e:
		await cl.Message(content=f"Error: {str(e)}").send()

if __name__ == "__main__":
	# Chainlit will automatically run the application
	pass
