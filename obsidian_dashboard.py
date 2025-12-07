#!/usr/bin/env python3
"""
Obsidian Dashboard Manager
A tool for managing knowledge dashboards within Obsidian vaults.
"""

import os
import sys
import click
import logging
from pathlib import Path
from typing import Optional
from datetime import datetime

from parallax_client import ParallaxClient

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class ObsidianDashboardError(Exception):
    """Custom exception for Obsidian dashboard operations"""
    pass


class ObsidianDashboardManager:
    """Main class for managing Obsidian dashboard operations"""

    def __init__(self, vault_path: str):
        self.vault_path = Path(vault_path).resolve()

        if not self.vault_path.exists():
            raise ObsidianDashboardError(f"Vault path does not exist: {self.vault_path}")

        if not self.vault_path.is_dir():
            raise ObsidianDashboardError(f"Vault path is not a directory: {self.vault_path}")

        self.root_dashboard_path = self.vault_path / "Dashboard.md"
        self.parallax_client = ParallaxClient()
        self.file_analyses = {}  # Store analyses for dashboard creation
        logger.info(f"Initialized dashboard manager for vault: {self.vault_path}")

    def validate_vault(self) -> bool:
        """Validate that the path contains a valid Obsidian vault"""
        # Check for common Obsidian indicators
        obsidian_config = self.vault_path / ".obsidian"
        if not obsidian_config.exists() or not obsidian_config.is_dir():
            logger.warning(".obsidian directory not found - may not be a valid Obsidian vault")

        # Check for markdown files
        md_files = list(self.vault_path.glob("*.md"))
        if not md_files:
            logger.warning("No markdown files found in vault root")

        return True



    def create_fallback_analysis(self, file_content: str, file_path: Optional[Path] = None) -> dict:
        """Create basic analysis when Parallax is unavailable"""
        lines = file_content.split('\n')

        # Try to extract title from first heading
        title = None
        for line in lines[:10]:
            if line.strip().startswith('# '):
                title = line.strip()[2:].strip()
                break

        # If no heading found, use filename (without extension)
        if not title and file_path:
            filename = file_path.stem  # Remove .md extension
            title = filename

        if not title:
            title = "Untitled"

        # Basic content analysis
        word_count = len(file_content.split())
        has_todos = any('TODO' in line.upper() or '- [ ]' in line for line in lines)

        summary = f"File '{title}' contains {word_count} words."
        if has_todos:
            summary += " Contains todo items."

        return {
            "summary": summary,
            "key_points": ["Basic file information extracted"],
            "insights": ["Parallax AI not available - using fallback analysis"],
            "todos": ["Set up Parallax server for full AI analysis"] if not has_todos else [],
            "tags": [],
            "connections": []
        }


    def get_dashboard_path_for_folder(self, folder_path: Path) -> Path:
        """Get the dashboard path for a specific folder"""
        return folder_path / "Dashboard.md"

    def read_folder_dashboard_context(self, folder_path: Path) -> str:
        """Read existing dashboard for a specific folder"""
        dashboard_path = self.get_dashboard_path_for_folder(folder_path)
        if dashboard_path.exists():
            try:
                with open(dashboard_path, 'r', encoding='utf-8') as f:
                    content = f.read()
                    logger.debug(f"Read folder dashboard context ({len(content)} chars) from {folder_path}")
                    return content
            except Exception as e:
                logger.error(f"Error reading folder dashboard {dashboard_path}: {e}")
                return ""
        else:
            logger.info(f"No existing dashboard found in folder: {folder_path}")
            return ""

    def scan_folder_files(self, folder_path: Path) -> list[Path]:
        """Scan a specific folder for markdown files (non-recursive)"""
        if not folder_path.exists():
            raise ObsidianDashboardError(f"Folder does not exist: {folder_path}")

        # Only scan immediate files in this folder (not recursive)
        md_files = list(folder_path.glob("*.md"))

        # Exclude dashboard files themselves to avoid recursion
        md_files = [f for f in md_files if "dashboard" not in f.name.lower()]

        logger.info(f"Found {len(md_files)} markdown files in {folder_path}")
        return md_files

    def process_folder(self, folder: Optional[str] = None) -> None:
        """Process all files in a specific folder and create/update its dashboard"""
        folder_path = self.vault_path / folder if folder else self.vault_path
        files = self.scan_folder_files(folder_path)

        # Get existing dashboard context for this folder
        folder_dashboard_context = self.read_folder_dashboard_context(folder_path)

        for file_path in files:
            try:
                self.process_file_with_folder_context(str(file_path), folder_path, folder_dashboard_context)
            except Exception as e:
                logger.error(f"Failed to process {file_path}: {e}")
                continue

        # Create/update the dashboard for this folder
        self.create_folder_dashboard(folder_path, files)

    def create_folder_dashboard(self, folder_path: Path, processed_files: list[Path]) -> None:
        """Create or update a dashboard for a specific folder"""
        dashboard_path = self.get_dashboard_path_for_folder(folder_path)

        # Read existing dashboard to preserve todos
        existing_todos = []
        if dashboard_path.exists():
            try:
                with open(dashboard_path, 'r', encoding='utf-8') as f:
                    existing_content = f.read()
                    existing_todos = self.extract_existing_todos_from_dashboard(existing_content)
            except Exception as e:
                logger.warning(f"Could not read existing dashboard: {e}")

        # Collect all todos from file analyses
        all_todos = []
        file_summaries = []

        for file_path in processed_files:
            if file_path in self.file_analyses:
                analysis = self.file_analyses[file_path]

                # Create relative path for Obsidian links
                try:
                    relative_path = file_path.relative_to(folder_path)
                    obsidian_link = str(relative_path).replace('.md', '')
                except ValueError:
                    obsidian_link = file_path.name.replace('.md', '')

                # Generate file summary
                file_summary = self.generate_file_summary_section(obsidian_link, analysis)
                file_summaries.append(file_summary)

                # Collect todos
                todos = analysis.get('todos', [])
                all_todos.extend(todos)

        # Combine existing and new todos, avoiding duplicates
        combined_todos = existing_todos + [todo for todo in all_todos if todo not in existing_todos]

        # Generate dashboard content
        dashboard_content = self.generate_folder_dashboard_content(folder_path, file_summaries, combined_todos)

        # Write dashboard
        try:
            with open(dashboard_path, 'w', encoding='utf-8') as f:
                f.write(dashboard_content)
            logger.info(f"Created/updated dashboard for folder: {folder_path}")
        except Exception as e:
            logger.error(f"Failed to write folder dashboard {dashboard_path}: {e}")

    def generate_folder_dashboard_content(self, folder_path: Path, file_summaries: list[str], todos: list[str]) -> str:
        """Generate dashboard content for a folder"""
        folder_name = folder_path.name or "Root"

        content_parts = [f"# {folder_name} Dashboard", ""]

        # AI-Extracted Todos section
        if todos:
            content_parts.append("## 📋 AI-Extracted Tasks")
            for todo in todos[:10]:  # Limit to 10 todos
                content_parts.append(f"- [ ] {todo}")
            content_parts.append("")

        # File summaries
        if file_summaries:
            content_parts.append("## 📄 File Summaries")
            content_parts.extend(file_summaries)

        content_parts.extend(["---", f"*Last processed: {datetime.now().strftime('%Y-%m-%d %H:%M')}*"])

        return "\n".join(content_parts)

    def generate_file_summary_section(self, obsidian_link: str, analysis: dict) -> str:
        """Generate the file summary section"""
        summary = analysis.get('summary', 'No summary available')
        key_points = analysis.get('key_points', [])

        section = f"### [[{obsidian_link}]]\n"
        section += f"**Summary:** {summary}\n\n"

        if key_points:
            section += "**Key Points:**\n"
            for point in key_points[:5]:  # Limit to 5 key points
                section += f"- {point}\n"
            section += "\n"

        return section

    def extract_existing_todos_from_dashboard(self, content: str) -> list[str]:
        """Extract existing todos from a dashboard content"""
        todos = []
        lines = content.split('\n')
        in_todos_section = False

        for line in lines:
            if line.strip() == '## 📋 AI-Extracted Tasks':
                in_todos_section = True
                continue
            elif line.startswith('## ') and in_todos_section:
                # End of todos section
                break
            elif in_todos_section and line.strip().startswith('- [ ]'):
                # Extract the todo text (remove the checkbox)
                todo_text = line.strip()[6:].strip()  # Remove "- [ ] "
                if todo_text:
                    todos.append(todo_text)

        return todos

    def process_file_with_folder_context(self, file_path: str, folder_path: Path, folder_context: str) -> None:
        """Process a single markdown file using folder dashboard context"""
        file_path = Path(file_path).resolve()

        if not file_path.exists():
            raise ObsidianDashboardError(f"File does not exist: {file_path}")

        if file_path.suffix.lower() != '.md':
            logger.warning(f"Skipping non-markdown file: {file_path}")
            return

        # Check if file is within the specified folder
        try:
            file_path.relative_to(folder_path)
        except ValueError:
            raise ObsidianDashboardError(f"File is not within folder {folder_path}: {file_path}")

        logger.info(f"Processing file: {file_path}")

        # Read file content
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                file_content = f.read()
        except Exception as e:
            logger.error(f"Error reading file {file_path}: {e}")
            return

        # Skip if file is too short or empty
        if len(file_content.strip()) < 50:
            logger.info(f"Skipping short/empty file: {file_path.name}")
            return

        # Analyze file with Parallax using folder dashboard context
        try:
            analysis = self.parallax_client.analyze_file_with_context(
                file_content, folder_context
            )

            # Store the analysis for dashboard creation
            self.file_analyses[file_path] = analysis
            logger.info(f"Successfully analyzed {file_path.name}")

        except Exception as e:
            logger.error(f"Failed to analyze {file_path.name}: {e}")
            # Create fallback analysis
            fallback_analysis = self.create_fallback_analysis(file_content, file_path)
            self.file_analyses[file_path] = fallback_analysis





@click.group()
@click.option('--verbose', '-v', is_flag=True, help='Enable verbose logging')
def cli(verbose):
    """Obsidian Dashboard Manager - Manage knowledge dashboards in Obsidian vaults"""
    if verbose:
        logging.getLogger().setLevel(logging.DEBUG)


@cli.command()
@click.argument('vault_path', type=click.Path(exists=True, file_okay=False, dir_okay=True))
@click.option('--folder', '-f', help='Specific folder to process (relative to vault root)')
def process(vault_path, folder):
    """Process files in the Obsidian vault"""
    try:
        manager = ObsidianDashboardManager(vault_path)
        manager.validate_vault()

        if folder:
            logger.info(f"Processing folder: {folder}")
            manager.process_folder(folder)
        else:
            logger.info("Processing entire vault")
            manager.process_folder()

    except ObsidianDashboardError as e:
        click.echo(f"Error: {e}", err=True)
        sys.exit(1)
    except Exception as e:
        click.echo(f"Unexpected error: {e}", err=True)
        sys.exit(1)


@cli.command()
@click.argument('vault_path', type=click.Path(exists=True, file_okay=False, dir_okay=True))
@click.option('--folder', '-f', help='Specific folder to watch (relative to vault root)')
def watch(vault_path, folder):
    """Watch vault for changes and process automatically"""
    try:
        manager = ObsidianDashboardManager(vault_path)
        manager.validate_vault()

        click.echo(f"Watching vault: {vault_path}")
        if folder:
            click.echo(f"Watching folder: {folder}")

        # TODO: Implement file watching
        click.echo("File watching not yet implemented - use 'process' command for now")

    except ObsidianDashboardError as e:
        click.echo(f"Error: {e}", err=True)
        sys.exit(1)


@cli.command()
@click.argument('vault_path', type=click.Path(exists=True, file_okay=False, dir_okay=True))
def validate(vault_path):
    """Validate Obsidian vault structure"""
    try:
        manager = ObsidianDashboardManager(vault_path)
        is_valid = manager.validate_vault()

        if is_valid:
            click.echo(f"✅ Valid Obsidian vault: {vault_path}")
        else:
            click.echo(f"⚠️  Potentially invalid vault: {vault_path}")
            sys.exit(1)

    except ObsidianDashboardError as e:
        click.echo(f"❌ Error: {e}", err=True)
        sys.exit(1)


@cli.command()
@click.argument('vault_path', type=click.Path(exists=True, file_okay=False, dir_okay=True))
@click.confirmation_option(prompt='This will delete the existing Dashboard.md. Are you sure?')
def reset(vault_path):
    """Reset/clear the dashboard for a fresh start"""
    try:
        manager = ObsidianDashboardManager(vault_path)
        manager.validate_vault()

        if manager.dashboard_path.exists():
            manager.dashboard_path.unlink()
            click.echo(f"🗑️  Deleted existing dashboard: {manager.dashboard_path}")
        else:
            click.echo("ℹ️  No dashboard file found to delete")

        click.echo("✅ Dashboard reset complete")

    except ObsidianDashboardError as e:
        click.echo(f"❌ Error: {e}", err=True)
        sys.exit(1)


if __name__ == '__main__':
    cli()
