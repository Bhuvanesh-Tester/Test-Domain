import json
import html  # To escape HTML characters
import google.generativeai as genai # Added for Gemini AI
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from webdriver_manager.chrome import ChromeDriverManager
from datetime import datetime
import os
from axe_selenium_python import Axe
import sys # Added for exit
from dotenv import load_dotenv
import base64 # To potentially encode screenshots if sending to a vision API

# --- Configuration & Setup ---
# Load environment variables from .env file if present
# Create a .env file in the specified path with GOOGLE_API_KEY=YOUR_KEY
dotenv_path = r'C:/Users/NTS0190/Documents/Check-test/env'
load_dotenv(dotenv_path=dotenv_path)
print(f"Attempting to load .env from: {dotenv_path}") # Debug path
print(f"GOOGLE_API_KEY loaded: {'Yes' if os.environ.get('GOOGLE_API_KEY') else 'No'}") # Debug key presence

# --- AI Model Configuration ---

def configure_genai(api_key):
    """Configures the Google Generative AI model."""
    if not api_key:
        print("Warning: GOOGLE_API_KEY environment variable not set. AI features will be skipped.", file=sys.stderr)
        return None
    try:
        genai.configure(api_key=api_key)
        # Using flash for speed, consider pro for potentially more detailed analysis/generation
        model = genai.GenerativeModel('gemini-1.5-flash')
        print("Successfully configured Generative AI model (Gemini).")
        return model
    except Exception as e:
        print(f"Error configuring Generative AI: {e}. AI features will be skipped.", file=sys.stderr)
        return None

# --- AI Scenario Generation Function ---

def generate_test_scenarios_with_ai(model, url, page_title, page_elements_summary=None):
    """
    Uses AI to generate relevant accessibility testing scenarios for the URL.

    Args:
        model: The configured GenerativeModel instance.
        url (str): The URL being tested.
        page_title (str): The title of the page for context.
        page_elements_summary (str, optional): A brief summary of key elements found (e.g., forms, buttons).

    Returns:
        str: Text containing suggested scenarios, or an error message.
    """
    if not model:
        return "AI model not configured."

    print("Starting AI generation of test scenarios...")

    prompt = f"""
Analyze the web page:
URL: {url}
Page Title: {page_title}
"""
    if page_elements_summary:
        prompt += f"Key Elements Found (summary): {page_elements_summary}\n"

    prompt += """
Based on the URL, title, and elements, suggest 5-7 specific user interaction scenarios to test for web accessibility (WCAG). Focus on common potential problem areas.

For each scenario, briefly describe:
1.  The action the user would take.
2.  The accessibility aspect being tested (e.g., keyboard navigation, screen reader announcements, error handling, focus management, contrast).

Example Scenarios:
- Action: Navigate through all interactive elements (links, buttons, form fields) using only the Tab and Shift+Tab keys. Test Aspect: Keyboard navigation order and focus visibility.
- Action: Submit a form with invalid data. Test Aspect: Accessible announcement and identification of errors.
- Action: Activate a modal dialog or dropdown menu. Test Aspect: Focus trapping within the component and screen reader announcements.

Generate the list of scenarios:
"""
    try:
        response = model.generate_content(prompt)
        scenarios_text = response.text
        print("AI scenario generation complete.")
        return scenarios_text
    except Exception as e:
        print(f"Error during AI scenario generation: {e}", file=sys.stderr)
        # Add block reason check if needed
        return f"Error during AI scenario generation: {e}"


# --- AI Violation Analysis Function ---
# (Same as previous version - analyze_violations_with_ai)
def analyze_violations_with_ai(model, violations, url):
    """ Uses AI to analyze axe-core violations. (Content unchanged) """
    if not model: return "AI model not configured."
    if not violations: return "No violations to analyze."
    print("Starting AI analysis of axe-core violations...")
    MAX_VIOLATIONS_FOR_PROMPT = 15
    violations_summary = []
    violations_sorted = sorted(violations, key=lambda v: {"critical": 0, "serious": 1, "moderate": 2, "minor": 3}.get(v.get('impact', 'minor'), 3))
    for i, v in enumerate(violations_sorted):
        if i >= MAX_VIOLATIONS_FOR_PROMPT:
            violations_summary.append(f"... and {len(violations_sorted) - MAX_VIOLATIONS_FOR_PROMPT} more violations.")
            break
        impact = v.get('impact', 'N/A')
        description = v.get('description', 'N/A')
        node_info = v.get('nodes', [{}])[0]
        selector = node_info.get('target', ['N/A'])[0]
        snippet = node_info.get('html', 'N/A')[:100]
        violations_summary.append(f"- Impact: {impact}, Description: {description}, Element: '{selector}', Snippet: `{snippet}...`")
    violations_text = "\n".join(violations_summary)
    prompt = f"""Analyze the following web accessibility violations found by axe-core for the page: {url}\n\nDetected Violations (Top {MAX_VIOLATIONS_FOR_PROMPT} shown):\n{violations_text}\n\nTotal violations found: {len(violations)}\n\nBased ONLY on the violations provided, please provide:\n1. A brief, high-level summary of the main types of accessibility issues present.\n2. Identify any potential patterns or likely root causes suggested by these violations (e.g., systemic issues with forms, images, keyboard navigation).\n3. Suggest general strategies or areas to focus on for remediation based on these findings.\n4. Comment briefly on the overall accessibility health suggested by these violations and their impacts.\n\nKeep the analysis concise and actionable for a development team. Do not invent issues not present in the list. Structure the response clearly."""
    try:
        safety_settings = [{"category": c, "threshold": "BLOCK_ONLY_HIGH"} for c in ["HARM_CATEGORY_HARASSMENT", "HARM_CATEGORY_HATE_SPEECH", "HARM_CATEGORY_SEXUALLY_EXPLICIT", "HARM_CATEGORY_DANGEROUS_CONTENT"]]
        response = model.generate_content(prompt, safety_settings=safety_settings)
        analysis_text = response.text
        print("AI axe-core violation analysis complete.")
        return analysis_text
    except Exception as e:
        print(f"Error during AI violation analysis: {e}", file=sys.stderr)
        try: # Check block reason
             if response.prompt_feedback.block_reason: return f"AI analysis generation blocked. Reason: {response.prompt_feedback.block_reason}"
        except Exception: pass
        return f"Error during AI violation analysis: {e}"


# --- Selenium Scan & Screenshot Function ---

def run_scan_and_screenshot(url, screenshot_dir="screenshots"):
    """
    Performs scan, takes screenshot, and gathers basic page info.

    Args:
        url (str): The URL to scan.
        screenshot_dir (str): Directory to save screenshots.

    Returns:
        tuple: (axe_results, screenshot_path, page_title, page_elements_summary)
               Returns (None, None, None, None) on major failure.
    """
    print(f"Setting up WebDriver for URL: {url}")
    axe_results = None
    screenshot_path = None
    page_title = "N/A"
    page_elements_summary = "N/A"
    driver = None

    try:
        # Ensure screenshot directory exists
        os.makedirs(screenshot_dir, exist_ok=True)

        options = webdriver.ChromeOptions()
        options.add_argument("--headless")
        options.add_argument("--no-sandbox")
        options.add_argument("--disable-dev-shm-usage")
        options.add_argument("--window-size=1920,1080") # Standard desktop size

        driver = webdriver.Chrome(service=Service(ChromeDriverManager().install()), options=options)
        driver.implicitly_wait(10) # Allow time for page elements to load

        print(f"Navigating to {url}...")
        driver.get(url)
        print("Page loaded.")
        page_title = driver.title

        # --- Take Screenshot ---
        timestamp_str = datetime.now().strftime("%Y%m%d_%H%M%S")
        safe_filename = url.split('//')[-1].replace('/', '_').replace(':', '_') + f"_{timestamp_str}.png"
        screenshot_path = os.path.join(screenshot_dir, safe_filename)
        print(f"Taking screenshot: {screenshot_path}")
        driver.save_screenshot(screenshot_path)
        print("Screenshot saved.")

        # --- Summarize Key Elements (Basic) ---
        # This is a very basic summary; more sophisticated analysis is possible
        forms = driver.find_elements("xpath", "//form")
        buttons = driver.find_elements("xpath", "//button | //input[@type='button'] | //input[@type='submit']")
        images = driver.find_elements("xpath", "//img")
        links = driver.find_elements("xpath", "//a[@href]")
        page_elements_summary = f"Forms: {len(forms)}, Buttons: {len(buttons)}, Images: {len(images)}, Links: {len(links)}"
        print(f"Page elements summary: {page_elements_summary}")


        # --- Axe Scan ---
        print("Initializing Axe...")
        axe = Axe(driver)
        print("Injecting axe-core script...")
        axe.inject()
        print("Running axe-core scan...")
        axe_results = axe.run()
        print("Axe-core scan complete.")

    except Exception as e:
        print(f"An error occurred during scan/screenshot: {e}", file=sys.stderr)
        # Return None for all values if setup/navigation fails critically
        return None, None, None, None
    finally:
        if driver:
            print("Closing WebDriver.")
            driver.quit()

    return axe_results, screenshot_path, page_title, page_elements_summary

# --- HTML Report Generation Function ---

def generate_html_report(
    axe_results,
    url,
    ai_violation_analysis=None,
    ai_suggested_scenarios=None, # New parameter
    ai_visual_analysis=None, # New parameter
    screenshot_path=None, # New parameter
    filename="accessibility_report.html"
    ):
    """ Generates HTML report including AI sections. """
    if not axe_results:
        print(f"No axe results to generate report for {url}.")
        return

    # Extract data from axe_results (same as before)
    violations = axe_results.get('violations', [])
    passes = axe_results.get('passes', [])
    incomplete = axe_results.get('incomplete', [])
    timestamp = axe_results.get('timestamp', datetime.now().isoformat())
    scan_url = axe_results.get('url', url)
    tool_options = axe_results.get('toolOptions', {})

    violations.sort(key=lambda v: {"critical": 0, "serious": 1, "moderate": 2, "minor": 3}.get(v.get('impact', 'minor'), 3))

    # --- HTML Structure ---
    # Added placeholders for new AI sections and screenshot
    html_content = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Accessibility Scan Report: {html.escape(scan_url)}</title>
    <style>
        /* CSS Styles (mostly unchanged, added styles for new sections) */
        body {{ font-family: sans-serif; line-height: 1.6; margin: 20px; background-color: #f9f9f9; color: #333; }}
        h1, h2, h3 {{ color: #0056b3; }}
        h1 {{ border-bottom: 2px solid #0056b3; padding-bottom: 10px; }}
        h2 {{ border-bottom: 1px solid #ccc; padding-bottom: 5px; margin-top: 30px; }}
        .summary-table {{ width: 100%; border-collapse: collapse; margin-bottom: 20px; background-color: #fff; box-shadow: 0 1px 3px rgba(0,0,0,0.1); }}
        .summary-table th, .summary-table td {{ border: 1px solid #ddd; padding: 10px; text-align: left; }}
        .summary-table th {{ background-color: #f2f2f2; }}
        .violation {{ border: 1px solid #ddd; margin-bottom: 20px; padding: 15px; background-color: #fff; box-shadow: 0 1px 3px rgba(0,0,0,0.1); border-left-width: 5px; }}
        .violation-critical {{ border-left-color: #dc3545; }}
        .violation-serious {{ border-left-color: #ffc107; }}
        .violation-moderate {{ border-left-color: #17a2b8; }}
        .violation-minor {{ border-left-color: #6c757d; }}
        .violation h3 {{ margin-top: 0; }}
        .violation p {{ margin: 5px 0; }}
        .violation strong {{ color: #555; }}
        .violation a {{ color: #007bff; text-decoration: none; }}
        .violation a:hover {{ text-decoration: underline; }}
        .node-list {{ list-style-type: none; padding-left: 0; }}
        .node-list li {{ background-color: #f8f9fa; border: 1px solid #eee; padding: 10px; margin-top: 10px; font-family: monospace; font-size: 0.9em; word-wrap: break-word; }}
        .node-list code {{ display: block; white-space: pre-wrap; background-color: #e9ecef; padding: 5px; border-radius: 3px; margin-top: 5px; }}
        .tag {{ display: inline-block; background-color: #e9ecef; color: #495057; padding: 2px 6px; margin-right: 5px; border-radius: 3px; font-size: 0.85em; }}
        .impact-critical {{ color: #dc3545; font-weight: bold; }}
        .impact-serious {{ color: #ffc107; font-weight: bold; }}
        .impact-moderate {{ color: #17a2b8; font-weight: bold; }}
        .impact-minor {{ color: #6c757d; font-weight: bold; }}
        .ai-section {{ background-color: #e6f7ff; border: 1px solid #b3e0ff; border-left: 5px solid #007bff; padding: 15px; margin-top: 20px; margin-bottom: 20px; white-space: pre-wrap; font-family: sans-serif; font-size: 0.95em; }} /* General AI section style */
        .ai-section h3 {{ margin-top: 0; color: #0056b3; }}
        .screenshot-section {{ margin-top: 20px; margin-bottom: 20px; }}
        .screenshot-section img {{ max-width: 100%; height: auto; border: 1px solid #ccc; box-shadow: 0 1px 3px rgba(0,0,0,0.1); }}

    </style>
</head>
<body>
    <h1>Accessibility Scan Report</h1>
    <p><strong>URL:</strong> <a href="{html.escape(scan_url)}" target="_blank">{html.escape(scan_url)}</a></p>
    <p><strong>Timestamp:</strong> {html.escape(timestamp)}</p>
    <p><strong>Axe-core version:</strong> {html.escape(tool_options.get('axeVersion', 'N/A'))}</p>

    <h2>Summary</h2>
    <table class="summary-table">
        <thead><tr><th>Result Type</th><th>Count</th></tr></thead>
         <tbody>
             <tr><td>Violations</td><td>{len(violations)}</td></tr>
             <tr><td>Passes</td><td>{len(passes)}</td></tr>
             <tr><td>Needs Review (Incomplete)</td><td>{len(incomplete)}</td></tr>
         </tbody>
    </table>

    <div class="ai-section">
        <h3>AI Suggested Testing Scenarios</h3>
        <p>These are AI-generated suggestions for manual or further automated testing:</p>
        <pre>{html.escape(ai_suggested_scenarios) if ai_suggested_scenarios else "AI scenario generation skipped or failed."}</pre>
    </div>
    <div class="screenshot-section">
        <h2>Page Screenshot & Visual Analysis</h2>
        """
    if screenshot_path and os.path.exists(screenshot_path):
        # Embed screenshot using base64 encoding
        try:
            with open(screenshot_path, "rb") as img_file:
                b64_string = base64.b64encode(img_file.read()).decode()
            html_content += f'<p><img src="data:image/png;base64,{b64_string}" alt="Screenshot of {html.escape(scan_url)}"></p>'
        except Exception as img_err:
             html_content += f"<p><em>Error embedding screenshot: {html.escape(str(img_err))}</em></p>"
             print(f"Error reading/embedding screenshot {screenshot_path}: {img_err}", file=sys.stderr)
    else:
        html_content += "<p><em>Screenshot not available.</em></p>"

    html_content += f"""

    <div class="ai-section">
        <h3>AI Analysis of Axe-Core Violations</h3>
        <pre>{html.escape(ai_violation_analysis) if ai_violation_analysis else "AI violation analysis skipped (no violations found, AI not configured, or an error occurred)."}</pre>
    </div>

    <h2>Axe-Core Violations ({len(violations)})</h2>
    """

    # (Violation details loop remains the same as previous version)
    if not violations:
        html_content += "<p>No violations found.</p>"
    else:
        for i, violation in enumerate(violations):
            impact = violation.get('impact', 'N/A')
            description = violation.get('description', 'N/A')
            help_text = violation.get('help', 'N/A')
            help_url = violation.get('helpUrl', '#')
            tags = violation.get('tags', [])
            nodes = violation.get('nodes', [])
            html_content += f"""<div class="violation violation-{impact}"><h3>{i+1}. {html.escape(description)}</h3>"""
            # ... (rest of violation details formatting) ...
            html_content += f"""<p><strong>Impact:</strong> <span class="impact-{impact}">{html.escape(impact.upper())}</span></p><p><strong>Help:</strong> {html.escape(help_text)} (<a href="{html.escape(help_url)}" target="_blank">Learn more</a>)</p><p><strong>Tags:</strong> {' '.join(f'<span class="tag">{html.escape(tag)}</span>' for tag in tags)}</p><p><strong>Affected Elements ({len(nodes)}):</strong></p><ul class="node-list">"""
            if not nodes: html_content += "<li>No specific elements identified.</li>"
            else:
                for node in nodes:
                    html_snippet = node.get('html', 'N/A')
                    selectors = node.get('target', ['N/A'])
                    html_content += f"""<li><strong>Selector(s):</strong> <code>{html.escape(', '.join(selectors))}</code><br><strong>HTML Snippet:</strong><code>{html.escape(html_snippet)}</code></li>"""
            html_content += """</ul></div>"""

    html_content += """
</body>
</html>
"""

    # Save the HTML file (same as before)
    try:
        with open(filename, 'w', encoding='utf-8') as f:
            f.write(html_content)
        print(f"HTML report successfully saved to: {os.path.abspath(filename)}")
    except Exception as e:
        print(f"Error saving HTML report to '{filename}': {e}", file=sys.stderr)


# --- Main Execution ---
if __name__ == "__main__":
    # --- Configuration ---
    target_url = "https://shinemeasurementdev.ckdigital.in/swatches" # Replace with your target URL
    gemini_api_key = os.environ.get("GOOGLE_API_KEY") # Get API key from .env or environment

    # --- Setup ---
    gemini_model = configure_genai(gemini_api_key) # Configure AI

    # --- Run Scan & Get Initial Data ---
    axe_results, screenshot_file, page_title, elements_summary = run_scan_and_screenshot(target_url)

    # Initialize AI results
    ai_scenarios = None
    ai_visual = None
    ai_violations = None

    # --- Run AI Analyses (if possible) ---
    if axe_results and gemini_model:
        # 1. Generate Scenarios
        ai_scenarios = generate_test_scenarios_with_ai(gemini_model, target_url, page_title, elements_summary)

        # 2. Analyze Axe Violations
        violations = axe_results.get('violations', [])
        if violations:
            ai_violations = analyze_violations_with_ai(gemini_model, violations, target_url)
        else:
            ai_violations = "No axe-core violations found, analysis not needed."

    elif axe_results and not gemini_model:
        # Handle case where scan worked but AI isn't configured
        ai_scenarios = "AI analysis skipped: GOOGLE_API_KEY not configured."
        ai_visual = "AI analysis skipped: GOOGLE_API_KEY not configured."
        ai_violations = "AI analysis skipped: GOOGLE_API_KEY not configured."
    elif not axe_results:
         print("Scan failed, skipping AI analysis and report generation.")
         sys.exit(1) # Exit if scan failed

    # --- Generate Report ---
    if axe_results:
        # Generate a filename
        safe_url_part = target_url.split('//')[-1].replace('/', '_').replace(':', '_').replace('?', '_').replace('&', '_')
        timestamp_str = datetime.now().strftime("%Y%m%d_%H%M%S")
        report_filename = f"C:/Users/NTS0190/Documents/Check-test/Report/accessibility_report_{safe_url_part}_{timestamp_str}.html"

        # Pass all results to the report function
        generate_html_report(
            axe_results,
            target_url,
            ai_violation_analysis=ai_violations,
            ai_suggested_scenarios=ai_scenarios,
            ai_visual_analysis=ai_visual,
            screenshot_path=screenshot_file, # Pass the path for embedding
            filename=report_filename
        )
    else:
        print(f"Failed to get accessibility results for {target_url}.")

    print("Script finished.")

