import pandas as pd
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait, Select
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import NoSuchElementException, TimeoutException, StaleElementReferenceException
import time
import re


class USTAMatchScraper:
    """Scraper for USTA TennisLink player match results."""

    def __init__(self, driver):
        """
        Initialize scraper with an existing WebDriver instance.

        Args:
            driver: Selenium WebDriver instance already navigated to player profile page
        """
        self.driver = driver
        self.wait = WebDriverWait(self.driver, 15)
        self.player_name = "Unknown"

    def _get_player_name(self) -> str:
        """Extract player name from page header."""
        try:
            # Try multiple selectors for player name
            selectors = ["h1", ".player-name", "[class*='player'] h1"]
            for sel in selectors:
                els = self.driver.find_elements(By.CSS_SELECTOR, sel)
                for el in els:
                    name = el.text.strip()
                    if name and 'USTA' not in name.upper():
                        return name
        except:
            pass
        return "Unknown"

    def _click_results_tab(self):
        """Navigate to RESULTS tab."""
        try:
            tabs = self.driver.find_elements(By.CSS_SELECTOR,
                                             "[role='tab'], .tab, button, a")
            for tab in tabs:
                if 'RESULTS' in tab.text.upper():
                    tab.click()
                    time.sleep(2)
                    return True
        except:
            pass
        return False

    def _select_category(self, value: str) -> bool:
        """Select competition category from dropdown."""
        try:
            dropdown = self.driver.find_element(
                By.CSS_SELECTOR, "select[aria-label='Competition Category']")
            Select(dropdown).select_by_value(value)
            time.sleep(2)
            return True
        except:
            return False

    def _select_year(self, value: str) -> bool:
        """Select year from dropdown."""
        try:
            dropdown = self.driver.find_element(
                By.CSS_SELECTOR, "select[aria-label='Year']")
            Select(dropdown).select_by_value(value)
            time.sleep(2)
            return True
        except:
            return False

    def _parse_match_header(self, row_element) -> dict:
        """Parse match header row containing Match # and details."""
        info = {}

        try:
            # Get match number from link
            link = row_element.find_element(By.CSS_SELECTOR, "a[href*='search=']")
            match_text = link.text
            match_num = re.search(r'Match #(\d+)', match_text)
            info['match_number'] = match_num.group(0) if match_num else None
        except:
            info['match_number'] = None

        try:
            # Get details from subtext
            subtext = row_element.find_element(By.CSS_SELECTOR, ".v-grid-cell__subtext")
            details = subtext.text

            # Extract date
            date_pat = r'(January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},\s+\d{4}'
            date_match = re.search(date_pat, details)
            info['date'] = date_match.group(0) if date_match else None

            # Extract level
            level_match = re.search(r'Level\s+(\d\.\d)', details)
            info['level'] = level_match.group(1) if level_match else None

            # Extract subflight/league
            subflight_match = re.search(r'Subflight\s+([^|]+)', details)
            info['subflight'] = subflight_match.group(1).strip() if subflight_match else None

            # Extract location - look for address pattern
            loc_parts = details.split('|')
            for part in loc_parts:
                if re.search(r'\d+\s+[A-Z]', part) or 'Center' in part or 'Park' in part:
                    info['location'] = part.strip()
                    break
        except:
            pass

        return info

    def _parse_match_result_row(self, row_element, match_info: dict, league_name: str, match_format: str) -> dict:
        """Parse a match result row."""
        result = {
            'format': match_format,
            'league': league_name,
            'team': None,
            'level': match_info.get('level'),
            'match_number': match_info.get('match_number'),
            'round': None,
            'date': match_info.get('date'),
            'location': match_info.get('location'),
            'position': None,
            'player': self.player_name,
            'partner': None,
            'opponent': None,
            'opp_partner': None,
            'outcome': None,
            'score': None
        }

        try:
            # Get all cells with their headers
            cells = row_element.find_elements(By.CSS_SELECTOR, ".v-grid-cell")

            # Track which team columns we've seen
            team_col_seen = False

            for cell in cells:
                try:
                    # Get header text (column name)
                    header_els = cell.find_elements(By.CSS_SELECTOR, ".v-grid-cell__header")
                    header = header_els[0].text.strip() if header_els else ""

                    # Get content
                    content_els = cell.find_elements(By.CSS_SELECTOR, ".v-grid-cell__content")
                    content = content_els[0].text.strip() if content_els else ""

                    # Get subtext (often partner name)
                    subtext_els = cell.find_elements(By.CSS_SELECTOR, ".v-grid-cell__subtext")
                    subtext = subtext_els[0].text.strip() if subtext_els else ""

                    # Get all links in cell (player names)
                    links = cell.find_elements(By.CSS_SELECTOR, "a[href*='profile']")
                    link_names = [l.text.strip() for l in links if l.text.strip()]

                    header_upper = header.upper()

                    # Team column (player's team) - usually first team column
                    if ('M18F' in header_upper or 'MVTC' in header_upper or
                        'UNITED' in header_upper) and not team_col_seen:
                        result['team'] = header
                        team_col_seen = True
                        if subtext:
                            result['partner'] = subtext
                        elif link_names:
                            result['partner'] = link_names[0] if link_names else None

                    # Opponent team column - second team column
                    elif ('M18F' in header_upper or 'PAS' in header_upper or
                          'MTC' in header_upper or 'GOATS' in header_upper) and team_col_seen:
                        if len(link_names) >= 1:
                            result['opponent'] = link_names[0]
                        if len(link_names) >= 2:
                            result['opp_partner'] = link_names[1]

                    # W-L column
                    elif 'W-L' in header_upper or content in ['W', 'L']:
                        result['outcome'] = content

                    # Results/Score
                    elif 'RESULT' in header_upper:
                        result['score'] = content

                    # Position of Play
                    elif 'POSITION' in header_upper:
                        result['position'] = content

                    # Round (tournaments)
                    elif 'ROUND' in header_upper:
                        result['round'] = content

                except StaleElementReferenceException:
                    continue
                except Exception:
                    continue

        except Exception as e:
            pass

        return result

    def _determine_format(self, league_name: str, category: str) -> str:
        """Determine match format from league name or category."""
        name_upper = league_name.upper() if league_name else ""

        if 'FLEX' in name_upper or category == 'USTA_FLEX':
            return 'flex'
        elif category == 'TOURNAMENT' or 'TOURNAMENT' in name_upper:
            return 'tournament'
        else:
            return 'league'

    def _click_see_more_and_load_all(self):
        """Click 'See More' button repeatedly until all results are loaded."""
        while True:
            try:
                # Scroll to bottom first to make button visible
                self.driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
                time.sleep(1)

                # Look for "See More" button with various selectors
                see_more_btn = None
                selectors = [
                    "//button[contains(text(), 'See More')]",
                    "//button[contains(text(), 'SEE MORE')]",
                    "//a[contains(text(), 'See More')]",
                    "//button[contains(@class, 'see-more')]",
                    "//button[contains(@class, 'load-more')]",
                    "//*[contains(@class, 'pagination')]//button",
                ]

                for sel in selectors:
                    btns = self.driver.find_elements(By.XPATH, sel)
                    for btn in btns:
                        if btn.is_displayed() and btn.is_enabled():
                            see_more_btn = btn
                            break
                    if see_more_btn:
                        break

                # Also try CSS selectors
                if not see_more_btn:
                    css_selectors = [
                        "button.see-more", "button.load-more",
                        ".v-pagination button", "[class*='see-more']",
                        "[class*='load-more']", "button[class*='more']"
                    ]
                    for sel in css_selectors:
                        btns = self.driver.find_elements(By.CSS_SELECTOR, sel)
                        for btn in btns:
                            if btn.is_displayed() and btn.is_enabled() and 'more' in btn.text.lower():
                                see_more_btn = btn
                                break
                        if see_more_btn:
                            break

                if see_more_btn:
                    # Scroll button into view and click
                    self.driver.execute_script("arguments[0].scrollIntoView(true);", see_more_btn)
                    time.sleep(0.5)
                    see_more_btn.click()
                    time.sleep(2)  # Wait for new content to load
                else:
                    # No more "See More" button found, all content loaded
                    break

            except (NoSuchElementException, StaleElementReferenceException):
                break
            except Exception as e:
                break

        # Final scroll to bottom then back to top
        self.driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
        time.sleep(1)
        self.driver.execute_script("window.scrollTo(0, 0);")
        time.sleep(1)

    def scrape(self, years: list = None, categories: list = None) -> pd.DataFrame:
        """
        Scrape match results from currently loaded USTA player profile.

        Args:
            years: List of years to scrape (e.g., ['2025', '2024']). None = all years
            categories: List of categories ['ALL', 'LEAGUE', 'TOURNAMENT', 'USTA_FLEX']. None = ALL

        Returns:
            DataFrame with match results
        """
        matches = []

        try:
            # Get player name
            self.player_name = self._get_player_name()

            # Navigate to results tab
            self._click_results_tab()
            time.sleep(2)

            # Click "See More" button to load all results, then scroll
            self._click_see_more_and_load_all()

            # Set up category filter
            cats = categories or ['ALL']
            yrs = years or ['all']

            for cat in cats:
                self._select_category(cat)

                for yr in yrs:
                    self._select_year(yr)
                    time.sleep(2)

                    # Click "See More" to load all results for this filter
                    self._click_see_more_and_load_all()

                    # Find all match groups (league sections)
                    groups = self.driver.find_elements(By.CSS_SELECTOR, ".v-grid__group-name")

                    for group_idx, group in enumerate(groups):
                        try:
                            league_name = group.text.strip()
                            match_format = self._determine_format(league_name, cat)

                            # Find the parent grid container
                            parent = group.find_element(By.XPATH,
                                                        "./ancestor::div[contains(@class, 'v-grid__content')]")

                            # Find all rows in this group
                            rows = parent.find_elements(By.CSS_SELECTOR, ".v-grid__row")

                            current_match_info = {}

                            for row in rows:
                                row_class = row.get_attribute('class') or ''
                                row_text = row.text

                                # Skip header rows
                                if 'header-row' in row_class:
                                    continue

                                # Check if this is a match header
                                if 'Match #' in row_text:
                                    current_match_info = self._parse_match_header(row)
                                    continue

                                # Check if this is a result row (has W or L)
                                if re.search(r'\bW\b|\bL\b', row_text):
                                    result = self._parse_match_result_row(
                                        row, current_match_info, league_name, match_format)

                                    if result['outcome']:
                                        matches.append(result)

                        except StaleElementReferenceException:
                            continue
                        except Exception:
                            continue

        except Exception as e:
            print(f"Error during scraping: {e}")

        df = pd.DataFrame(matches)

        # Clean up dataframe
        if not df.empty:
            # Reorder columns
            col_order = ['format', 'league', 'team', 'level', 'match_number', 'round',
                         'date', 'location', 'position', 'player', 'partner',
                         'opponent', 'opp_partner', 'outcome', 'score']
            df = df[[c for c in col_order if c in df.columns]]

        return df


def scrape_usta_matches(driver, years: list = None, categories: list = None) -> pd.DataFrame:
    """
    Convenience function to scrape USTA match results from an open WebDriver.

    Args:
        driver: Selenium WebDriver instance already on player profile page
        years: List of years to filter (None = all)
        categories: List of competition categories (None = all)

    Returns:
        DataFrame with columns: format, league, team, level, match_number, round,
        date, location, position, player, partner, opponent, opp_partner, outcome, score

    Example:
        from selenium import webdriver

        driver = webdriver.Chrome()
        driver.get("https://www.usta.com/en/home/play/player-search/profile.html#uaid=2018748509")

        df = scrape_usta_matches(driver, years=['2025'], categories=['LEAGUE'])

        driver.quit()
    """
    scraper = USTAMatchScraper(driver)
    return scraper.scrape(years=years, categories=categories)


if __name__ == "__main__":
    # Example usage
    from selenium import webdriver

    driver = webdriver.Chrome()

    try:
        url = "https://www.usta.com/en/home/play/player-search/profile.html#uaid=2018748509"
        driver.get(url)
        time.sleep(3)  # Give page time to load

        df = scrape_usta_matches(driver, years=['2025'])

        print(f"Found {len(df)} matches")
        print(df.to_string())

        # Save to CSV
        df.to_csv("usta_match_results.csv", index=False)

    finally:
        driver.quit()