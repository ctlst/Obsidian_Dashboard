"""
Parallax AI Client for Obsidian Dashboard
Handles communication with local or remote Parallax servers for content analysis.
"""

import os
import json
import logging
from typing import Dict, Any, Optional
from urllib.parse import urljoin
import requests
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

logger = logging.getLogger(__name__)


class ParallaxClient:
    """Client for interacting with Parallax AI servers"""

    def __init__(self, endpoint: Optional[str] = None, timeout: int = 30):
        """
        Initialize Parallax client

        Args:
            endpoint: Parallax server URL (defaults to localhost)
            timeout: Request timeout in seconds
        """
        self.endpoint = endpoint or os.getenv('PARALLAX_ENDPOINT', 'http://localhost:3001')
        self.timeout = timeout

        # Ensure endpoint ends with /v1/chat/completions
        if not self.endpoint.endswith('/v1/chat/completions'):
            self.endpoint = urljoin(self.endpoint.rstrip('/') + '/', 'v1/chat/completions')

        logger.info(f"Initialized Parallax client with endpoint: {self.endpoint}")

    def _make_request(self, messages: list, **kwargs) -> Dict[str, Any]:
        """Make a request to Parallax server"""
        payload = {
            "messages": messages,
            "max_tokens": kwargs.get('max_tokens', 1024),
            "temperature": kwargs.get('temperature', 0.7),
            "stream": False,  # We want complete responses for processing
            **kwargs
        }

        try:
            response = requests.post(
                self.endpoint,
                json=payload,
                timeout=self.timeout,
                headers={'Content-Type': 'application/json'}
            )
            response.raise_for_status()

            result = response.json()

            if 'choices' not in result or not result['choices']:
                raise ValueError("Invalid response format from Parallax")

            content = result['choices'][0]['message']['content']
            logger.debug(f"Received response ({len(content)} chars)")
            return content

        except requests.exceptions.RequestException as e:
            logger.error(f"Request failed: {e}")
            raise
        except (KeyError, IndexError, json.JSONDecodeError) as e:
            logger.error(f"Response parsing failed: {e}")
            raise ValueError(f"Invalid response from Parallax server: {e}")

    def chat(self, prompt: str, **kwargs) -> str:
        """Simple chat completion"""
        messages = [{"role": "user", "content": prompt}]
        return self._make_request(messages, **kwargs)

    def analyze_file_with_context(self, file_content: str, dashboard_context: str, **kwargs) -> Dict[str, Any]:
        """
        Analyze a file using dashboard context

        Args:
            file_content: Content of the file to analyze
            dashboard_context: Existing dashboard content for context
            **kwargs: Additional parameters for Parallax

        Returns:
            Dict containing summary, insights, and todos
        """

        # Limit context sizes to avoid token limits
        max_context_chars = 2000
        max_file_chars = 4000

        truncated_context = dashboard_context[:max_context_chars] if dashboard_context else ""
        truncated_file = file_content[:max_file_chars]

        context_note = ""
        if truncated_context.strip():
            context_note = "\n\nEXISTING DASHBOARD CONTEXT - Check this for task completion status before suggesting new todos. If tasks mentioned in the file have already been completed according to the dashboard, do not include them in the todos list."

        prompt = f"""You are analyzing a markdown file from an Obsidian vault to create a knowledge dashboard summary.

DASHBOARD CONTEXT (existing knowledge base):
{truncated_context}{context_note}

FILE CONTENT TO ANALYZE:
{truncated_file}

Please provide a JSON response with the following structure:
{{
    "summary": "2-3 sentence summary of the file's main content",
    "key_points": ["list", "of", "key", "points"],
    "insights": ["any", "insights", "or", "connections", "to", "existing", "content"],
    "todos": ["actionable", "items", "extracted", "from", "content", "NOT", "already", "completed"],
    "tags": ["relevant", "tags", "for", "categorization"],
    "connections": ["links", "to", "other", "files", "mentioned"]
}}

IMPORTANT: Only include todos that are NEW or NOT already marked as completed in the dashboard context. Focus on extracting actionable information and relationships that would be valuable for a knowledge dashboard."""

        try:
            response_text = self.chat(prompt, **kwargs)

            # Try to parse JSON response, handling Parallax's special token format
            try:
                # First try direct JSON parsing
                result = json.loads(response_text)
                logger.info("Successfully parsed JSON response from Parallax")
                return result
            except json.JSONDecodeError:
                # Check if response contains Parallax special tokens and markdown formatting
                # Look for the final assistant response that contains the JSON
                final_message_start = '<|start|>assistant<|channel|>final<|message|>'
                if final_message_start in response_text:
                    start_idx = response_text.find(final_message_start) + len(final_message_start)
                    # Find the end of this message (either <|end|> or end of response)
                    end_markers = ['<|end|>', '<|channel|>', '<|message|>']
                    end_idx = len(response_text)
                    for marker in end_markers:
                        marker_idx = response_text.find(marker, start_idx)
                        if marker_idx != -1 and marker_idx < end_idx:
                            end_idx = marker_idx

                    extracted_content = response_text[start_idx:end_idx].strip()

                    # Check if content is wrapped in markdown code blocks
                    if extracted_content.startswith('```json') and extracted_content.endswith('```'):
                        json_content = extracted_content[7:-3].strip()  # Remove ```json and ```
                        try:
                            result = json.loads(json_content)
                            logger.info("Successfully parsed JSON from Parallax final message")
                            return result
                        except json.JSONDecodeError:
                            pass
                    elif extracted_content.startswith('```') and extracted_content.endswith('```'):
                        json_content = extracted_content[3:-3].strip()  # Remove ``` and ```
                        try:
                            result = json.loads(json_content)
                            logger.info("Successfully parsed JSON from markdown code block")
                            return result
                        except json.JSONDecodeError:
                            pass
                # Also try looking for <|message|> and <|end|> pattern
                elif '<|message|>' in response_text and '<|end|>' in response_text:
                    # Extract content between <|message|> and <|end|>
                    start_marker = '<|message|>'
                    end_marker = '<|end|>'

                    start_idx = response_text.find(start_marker)
                    if start_idx != -1:
                        start_idx += len(start_marker)
                        end_idx = response_text.find(end_marker, start_idx)
                        if end_idx != -1:
                            extracted_content = response_text[start_idx:end_idx].strip()

                            # Check if content is wrapped in markdown code blocks
                            if extracted_content.startswith('```json') and extracted_content.endswith('```'):
                                json_content = extracted_content[7:-3].strip()  # Remove ```json and ```
                                try:
                                    result = json.loads(json_content)
                                    logger.info("Successfully parsed JSON from Parallax special tokens")
                                    return result
                                except json.JSONDecodeError:
                                    pass
                            elif extracted_content.startswith('```') and extracted_content.endswith('```'):
                                json_content = extracted_content[3:-3].strip()  # Remove ``` and ```
                                try:
                                    result = json.loads(json_content)
                                    logger.info("Successfully parsed JSON from markdown code block")
                                    return result
                                except json.JSONDecodeError:
                                    pass

                # Fallback: extract information from text response
                logger.warning("Failed to parse JSON, using fallback parsing")
                return self._parse_text_response(response_text)

        except Exception as e:
            logger.error(f"Analysis failed: {e}")
            # Return a basic fallback response
            return {
                "summary": f"Failed to analyze file: {str(e)}",
                "key_points": [],
                "insights": [],
                "todos": [],
                "tags": [],
                "connections": []
            }

    def _parse_text_response(self, response_text: str) -> Dict[str, Any]:
        """Fallback parsing when JSON parsing fails"""
        # Simple text-based extraction
        lines = response_text.split('\n')

        summary = ""
        key_points = []
        insights = []
        todos = []
        tags = []
        connections = []

        current_section = None

        for line in lines:
            line = line.strip()
            if not line:
                continue

            # Detect sections
            if line.lower().startswith('summary'):
                current_section = 'summary'
                continue
            elif 'key points' in line.lower() or 'key_points' in line.lower():
                current_section = 'key_points'
                continue
            elif 'insights' in line.lower():
                current_section = 'insights'
                continue
            elif 'todos' in line.lower() or 'action' in line.lower():
                current_section = 'todos'
                continue
            elif 'tags' in line.lower():
                current_section = 'tags'
                continue
            elif 'connections' in line.lower() or 'links' in line.lower():
                current_section = 'connections'
                continue

            # Add content to current section
            if current_section == 'summary':
                summary += line + " "
            elif current_section == 'key_points':
                if line.startswith(('- ', '* ', '• ')):
                    key_points.append(line[2:])
            elif current_section == 'insights':
                if line.startswith(('- ', '* ', '• ')):
                    insights.append(line[2:])
            elif current_section == 'todos':
                if line.startswith(('- ', '* ', '• ')):
                    todos.append(line[2:])
            elif current_section == 'tags':
                if line.startswith(('- ', '* ', '• ')):
                    tags.append(line[2:])
            elif current_section == 'connections':
                if line.startswith(('- ', '* ', '• ')):
                    connections.append(line[2:])

        return {
            "summary": summary.strip(),
            "key_points": key_points,
            "insights": insights,
            "todos": todos,
            "tags": tags,
            "connections": connections
        }

    def test_connection(self) -> bool:
        """Test connection to Parallax server"""
        try:
            # Simple test request
            response = self.chat("Hello", max_tokens=10)
            logger.info("Parallax connection test successful")
            return True
        except Exception as e:
            logger.error(f"Parallax connection test failed: {e}")
            return False
