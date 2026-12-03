"""The Part 1 coding agent: fix a software issue and submit a git patch."""

from __future__ import annotations

import json
from typing import Any

from harness.agent.base import (
    DEFAULT_COMPACTION_KEEP_RECENT_STEPS,
    DEFAULT_COMPACTION_MAX_TOKENS,
    Agent,
)
from harness.agent.tools import EXECUTE_TOOL, SEND_MESSAGE_TOOL
from harness.env import Environment
from harness.agent.base import format_tool_output

class CodeAgent(Agent):
    """An agent that fixes a software issue and submits a git patch."""

    def __init__(
        self,
        task: str,
        environment: Environment,
        model: str | None = None,
        logs_save_path: str | None = None,
        step_limit: int = 100,
        skills_path: str | None = None,
        auto_stop_environment: bool = True,
        compact_threshold_tokens: int | None = None,
        compaction_keep_recent_steps: int = DEFAULT_COMPACTION_KEEP_RECENT_STEPS,
        compaction_max_tokens: int = DEFAULT_COMPACTION_MAX_TOKENS,
    ):
        super().__init__(
            environment=environment,
            model=model,
            logs_save_path=logs_save_path,
            step_limit=step_limit,
            skills_path=skills_path,
            auto_stop_environment=auto_stop_environment,
            compact_threshold_tokens=compact_threshold_tokens,
            compaction_keep_recent_steps=compaction_keep_recent_steps,
            compaction_max_tokens=compaction_max_tokens,
        )
        self.task = task
        self.submitted_patch = ""

        # TODO(Part 1.3): Make the `execute` and `send_message` tools available
        # to the agent.
        self.environment = environment
        self.tools.extend([EXECUTE_TOOL, SEND_MESSAGE_TOOL])

        # TODO(1.1.b): Construct the system prompt and task_prompt. These
        # should be usable by the `Agent.build_prompt` method.
        self.system_prompt = f"""You are an expert software engineer. Here is some information about the system you are working on: 

        <system_information>
        {{
        "machine": {self.environment.machine},
        "release": {self.environment.release},
        "system": {self.environment.system},
        "version": {self.environment.version}
        }}
        </system_information>
        """
        self.task_prompt = f"""You are given a software project and a task to fix a software issue and submit a git patch.
        
        Here is your specific task: {self.task}
        """
        # TODO(1.4): If any skills are available to the agent, make their
        # descriptions/metadata available to the agent in the prompt.
        if self.skills: 
            catalog = "\n".join(skill["metadata"] for skill in self.skills.values())
            self.system_prompt += f"""
                Reusable skills are available. Call `invoke_skill` with a skill's name to load its instructions.
                
                <skills>
                {catalog}
                </skills>
            """

    def execute_tool_calls(
        self, tool_calls: list[dict[str, Any]]
    ) -> list[dict[str, str]]:
        """Execute ``execute`` and ``send_message`` calls in the code sandbox."""

        # TODO(Part 1.3): Parse each call, execute recognized tools, and return
        # one message per call (there may be multiple tool calls in one agent
        # response!). Malformed JSON and unknown tools must become recoverable
        # observations relayed to the agent instead of exceptions.
        ret = []

        for call in tool_calls:
            func = call.get("function", {})
            func_name = func.get("name", "unknown")
            current_dict = {"role": "tool", "tool_call_id": call.get("id"), "name": func_name}
            output = ""

            try: 
                arguments = func.get("arguments")
                arguments = json.loads(arguments)
            except:
                if func.get("arguments"): 
                    output = f"Malformed JSON found in the arguments, Please check the arguments for a valid json"
                    current_dict["content"] = output
                    current_dict["arguments"] = func["arguments"]
                else: 
                    output = f"Arguments not found for tool, please check this parameter again."
                    current_dict["content"] = output
                    current_dict["arguments"] = None
                ret.append(current_dict)
                continue

            if func_name == "execute": 
                if isinstance(arguments, dict): 
                    try: 
                        output = format_tool_output(self.environment.execute(**arguments))
                    except: 
                        output = f"Arugmnets provided are invalid and function call is unsuccessful. Please look revview the tool definition provided"
                else: 
                    output = f"Arguments provided is not in the format required, {type(arguments)} is wrong. Please check the argument format"
            elif func_name == "send_message": 
                output = "Message sent successfully to the user"
            elif func_name == "invoke_skill":
                skill_name = arguments.get("name") if isinstance(arguments, dict) else None
                skill = self.skills.get(skill_name) if skill_name else None
                output = skill["content"] if skill else f"Unknown skill: {skill_name}, Please check the skills available and use them correctly."
            else: 
                output = f"Unknown tool call usage, Please check the tool call specs for valid tools available"
            current_dict["content"] = output
            current_dict["arguments"] = arguments
            ret.append(current_dict)

        return ret