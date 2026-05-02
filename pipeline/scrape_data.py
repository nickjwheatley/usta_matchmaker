from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import NoSuchElementException, StaleElementReferenceException

from pipeline.scrape_data_claude import scrape_usta_matches
from pipeline.scrape_data_chatgpt import scrape_usta_matches

import time
import configparser
import pandas as pd
import os
import datetime as dt
import numpy as np
import re

def get_all_teams_and_players(driver, wait_time=3):
    """
    Click through every team link in the standings,
    then every player in that team roster.
    """
    wait = WebDriverWait(driver, 60)

    # Get all team links initially
    team_links = wait.until(
        EC.presence_of_all_elements_located((By.CSS_SELECTOR, "#TeamSummary a"))
    )

    players_data = []

    for i in range(len(team_links)):
        # Refresh list each iteration
        team_links = driver.find_elements(By.CSS_SELECTOR, "#TeamSummary a")
        team_name = team_links[i].text
        # print(f"Clicking team: {team_name}")
        # team_links[i].click()
        driver.execute_script("arguments[0].click();", team_links[i])

        # Wait for team results to load
        time.sleep(3)

        # wait for roster header
        wait.until(EC.presence_of_element_located((By.ID, "ctl00_mainContent_tblTeamsummaryForPlayers")))

        # now loop players
        while True:
            try:
                players_header = wait.until(
                    EC.presence_of_element_located((By.ID, "ctl00_mainContent_tblTeamsummaryForPlayers"))
                )
                roster_table = players_header.find_element(
                    By.XPATH,
                    "following-sibling::div[@class='wide-scrollx-wrapper']//table[contains(@class,'CommonTable')]"
                )
                player_links = roster_table.find_elements(By.TAG_NAME, "a")
                break
            except StaleElementReferenceException:
                continue  # retry until fresh

        for j in range(len(player_links)):
            # Re-acquire each time after navigating back
            # now loop players
            while True:
                try:
                    players_header = wait.until(
                        EC.presence_of_element_located((By.ID, "ctl00_mainContent_tblTeamsummaryForPlayers"))
                    )
                    roster_table = players_header.find_element(
                        By.XPATH,
                        "following-sibling::div[@class='wide-scrollx-wrapper']//table[contains(@class,'CommonTable')]"
                    )
                    player_links = roster_table.find_elements(By.TAG_NAME, "a")
                    break
                except StaleElementReferenceException:
                    continue  # retry until fresh
            player_links = roster_table.find_elements(By.TAG_NAME, "a")

            player_name = player_links[j].text.upper()

            # Skip blank cells
            if (player_name == '') | (player_name is None):
                continue

            # print(f"  Clicking player: {player_name}")

            driver.execute_script("arguments[0].click();", player_links[j])

            # Wait for detail page (replace selector with something unique there)
            wait.until(EC.presence_of_element_located((By.CSS_SELECTOR, "h1, .playerDetailHeader")))

            # Wait for the profile table
            profile_table = wait.until(
                EC.presence_of_element_located(
                    (By.XPATH, "//table[@id='ctl00_mainContent_tblIndividualAnchor']")
                )
            )

            # Extract data from the table
            rows = profile_table.find_elements(By.TAG_NAME, "tr")
            values = rows[1].find_elements(By.TAG_NAME, "td")

            name = values[0].text.strip()
            city_state = values[1].text.strip()
            try:
                ntrp = float(values[2].text.strip())
            except ValueError:
                ntrp = None  # in case of missing or non-float

            city_state_split = city_state.split(', ')
            if len(city_state_split) < 2:
                city = None
                state = None
            else:
                city = city_state_split[0]
                state = city_state_split[1]

            players_data.append({
                "player_name": name,
                "usta_id": np.nan,
                'City': city,
                "State": state,
                "NTRP": ntrp,
                'Team': team_name
            })

            driver.back()

            # Wait until roster table is back
            wait.until(EC.presence_of_element_located((By.CSS_SELECTOR, "table.CommonTable.Segmented.last")))

    return players_data

def get_player_wtns(driver, name=None, target_city='Phoenix', usta_id=None):
    # Navigate to the USTA player search page
    search_url = "https://www.usta.com/en/home/play/player-search.html"
    driver.get(search_url)

    # Allow the page to load fully
    time.sleep(3)

    # Find the input field by its ID
    search_box = driver.find_element(By.ID, "gridsearch-5689e82879-input")

    if 'ahmed' in name.lower():
        print('test')

    if usta_id is None:
        search_criteria = name
    else:
        search_criteria = int(usta_id)

    # Clear any pre-filled text, type a name, and hit ENTER
    search_box.clear()
    search_box.send_keys(search_criteria)
    search_box.send_keys(Keys.RETURN)

    # Wait for search results to load
    time.sleep(3)

    # Search for AZ record if the there's more than 1 result
    if len(driver.find_elements(By.ID, "text-fbd3cde906")) != 0:
        # Find the row that matches BOTH name and city
        row = driver.find_element(
            By.XPATH,
            f"""
            //div[@role='row'
                and .//span[contains(
                    translate(., 'abcdefghijklmnopqrstuvwxyz', 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'),
                    '{name.upper()}'
                )]
                and .//p[
                    translate(normalize-space(.), 'abcdefghijklmnopqrstuvwxyz', 'ABCDEFGHIJKLMNOPQRSTUVWXYZ')
                    = '{target_city.upper()}'
                ]
            ]
            """)

        # Do something with that row (example: click)
        row.click()

    # Get WTN data
    wtn_types = [x.text for x in driver.find_elements(By.CLASS_NAME, 'v-form-wtn-widget__section-title')]
    wtn_ratings = [float(x.text) for x in driver.find_elements(By.CLASS_NAME, 'v-form-wtn-widget__section-value')]
    wtn_confidences = [x.text for x in driver.find_elements(By.CLASS_NAME, 'v-form-wtn-widget__section-confidence')]

    return list(zip(wtn_types, wtn_ratings, wtn_confidences))


def get_player_match_history(driver, player_name):

    wait = WebDriverWait(driver, 60)

    url = driver.current_url

    # Replace the tab=... part safely
    if "tab=" in url:
        new_url = url.replace("tab=tournaments", "tab=results")
    else:
        # just append if not present
        new_url = url + "&tab=results"

    driver.get(new_url)

    if "Sign In" in driver.page_source:
    # Try to locate the sign-in button
        sign_in_button = driver.find_elements(By.CSS_SELECTOR, "button.v-authentication-button")

        if sign_in_button:
            # print("🔑 Sign In button found, clicking it...")
            driver.execute_script("arguments[0].click();", sign_in_button[0])
            time.sleep(1)

            results_tab = wait.until(
                EC.presence_of_element_located((By.XPATH, "//li[span[text()='Results']]"))
            )
            driver.execute_script("arguments[0].click();", results_tab)
            time.sleep(1)
        # else:
            # print("✅ Already signed in (no Sign In button found)")

    time.sleep(1)
    scroll_until_button_and_click(driver)
    time.sleep(5)

    # match_results_claude = scrape_usta_matches(driver)
    # match_results_chatgpt = scrape_usta_matches(driver, player_name)

    # results_section = driver.find_elements(
    #     By.CSS_SELECTOR,
    #     "div.apicontainer"
    # )[0]
    #
    # match_cells = results_section.find_elements(By.CSS_SELECTOR, "div[role='table']")
    match_cells = driver.find_elements(By.XPATH, "//div[@id='container-a622460ba7']")

    return match_cells


def scroll_until_button_and_click(driver, max_scrolls=10, pause=1):
    for i in range(max_scrolls):
        try:
            see_more_btn = driver.find_element(By.CSS_SELECTOR, "button.v-grid__pagination-button")

            # Scroll into view + nudge
            driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", see_more_btn)
            driver.execute_script("window.scrollBy(0, 200);")
            time.sleep(0.5)

            # Use JavaScript click to bypass "element click intercepted"
            driver.execute_script("arguments[0].click();", see_more_btn)
            # print("✅ Found and clicked 'See More'")
            return True
        except NoSuchElementException:
            driver.execute_script("window.scrollBy(0, 600);")
            time.sleep(pause)

    print("❌ 'See More' button not found after scrolling")
    return False


def parse_match_data_v2(match_cells, player_name):
    match_data = {
        'format': [],
        'league': [],
        'level': [],
        'match_number': [],
        'round': [],
        'date': [],
        'location': [],
        'position': [],
        'player': [],
        'partner': [],
        'opponent': [],
        'opp_partner': [],
        'outcome': [],
        'score': []
    }

    # Shallow copy
    tmp_match_data_template = {k: v.copy() for k, v in match_data.items()}

    base_rounds = ['R64', 'R32', 'R16', 'QF', 'SF', 'F']
    tournament_rounds = base_rounds + ['C-' + x for x in base_rounds]
    tournament_rounds += ['E-' + x for x in base_rounds]
    tournament_rounds += ['N-' + x for x in base_rounds]
    tournament_rounds += ['V-' + x for x in base_rounds]
    tournament_rounds += ['PL-' + x for x in base_rounds]
    tournament_rounds += ['W-' + x for x in base_rounds]
    tournament_rounds += ['S-' + x for x in base_rounds]
    tournament_rounds += ['SW-' + x for x in base_rounds]
    tournament_rounds += ['SE-' + x for x in base_rounds]
    tournament_rounds += ['NW-' + x for x in base_rounds]
    tournament_rounds += [x + '-Q' for x in tournament_rounds]
    tournament_rounds += ['Round 1', 'Round 2', 'Round 3', 'Round 4', 'Round 5']

    names_iter = 0
    in_player_names = False
    tmp_names = []
    in_tournament = False
    in_flex = False
    in_league = False

    for cell in match_cells:
        tmp_match_data = {k: v.copy() for k, v in tmp_match_data_template.items()}
        for i, row in enumerate(cell.text.split('\n')):
            if '|' in row:
                split_data = row.split(' | ')
                if len(split_data) == 6:
                    tmp_match_data['format'].append('league')
                    tmp_match_data['level'].append(float(split_data[2].split(' ')[1]))
                    tmp_match_data['location'].append(split_data[4])
                    date_str = split_data[-1]
                    tmp_match_data['date'].append(dt.datetime.strptime(date_str, "%B %d, %Y").date())
                    tmp_match_data['league'].append(split_data[1])
                    tmp_match_data['round'].append(np.nan)

                    in_league = True
                    in_tournament = False
                    in_flex = False

                elif len(split_data) == 5:
                    tmp_match_data['format'].append('league')
                    tmp_match_data['level'].append(float(split_data[2].split(' ')[1]))
                    tmp_match_data['location'].append(np.nan)
                    date_str = split_data[-1]
                    tmp_match_data['date'].append(dt.datetime.strptime(date_str, "%B %d, %Y").date())
                    tmp_match_data['league'].append(split_data[1])
                    tmp_match_data['round'].append(np.nan)

                    in_league = True
                    in_tournament = False
                    in_flex = False

                elif len(split_data) == 4:
                    in_league = False
                    in_tournament = True
                    in_flex = False
                elif len(split_data) == 2:
                    tmp_match_data['format'].append('flex')
                    tmp_match_data['location'].append(np.nan)
                    date_str = split_data[-1]
                    tmp_match_data['date'].append(dt.datetime.strptime(date_str, "%B %d, %Y").date())
                    tmp_match_data['league'].append(np.nan)
                    tmp_match_data['level'].append(np.nan)
                    tmp_match_data['round'].append(np.nan)

                    in_league = False
                    in_flex = True
                    in_tournament = False
                # else:
                #     skip_parent = True
                #     break
            # elif re.search(r'\b\d{4}\b', row):
            #     match_data['league'].append(row)
            elif 'match #' in row.lower():
                # Make fill missing cells in previous match with nan
                expected_items = len(tmp_match_data['match_number'])
                for k in tmp_match_data.keys():
                    if len(tmp_match_data[k]) != expected_items:
                        tmp_match_data[k].append(np.nan)
                tmp_match_data['match_number'].append(row)
            elif in_league & (row.upper() == 'POSITION OF PLAY'):
                in_player_names = True
            elif in_flex & (row.upper() == 'RESULTS'):
                in_player_names = True
            elif in_tournament & (row in tournament_rounds):
                in_player_names = True
                tmp_match_data['round'].append(row)
                tmp_match_data['location'].append(np.nan)
                tmp_match_data['date'].append(np.nan)
                tmp_match_data['league'].append(np.nan)
                tmp_match_data['match_number'].append(np.nan)
                tmp_match_data['format'].append('tournament')
                tmp_match_data['level'].append(np.nan)

            elif (row in ('W', 'L')) | ((row == 'N/A') & in_player_names):
                tmp_match_data['outcome'].append(row)
            elif (((re.search(r"\(\d{2,}-\d{2,}\)|\b\d-\d\b", row) is not None) & ('NTRP' not in row)) |
                  ('wd.' in row.lower()) |
                  (re.search(r"\bW\d\b", row) is not None) |
                  ((re.search(r"\bN/A\b", row) is not None) & (not in_player_names)) |
                  ((re.search(r"\bDEF\b", row) is not None)) |
                  ((re.search(r"\bWOWO\b", row) is not None)) |
                  ((re.search(r"\bOA\b", row) is not None)) |
                  ((re.search(r"\bWO\b", row) is not None)) |
                  (re.search(r"\bD\d\b", row) is not None)):
                tmp_match_data['score'].append(row)
            elif row in ['1S', '2S', '3S', '1D', '2D', '3D','1MD','1MS','1MX','2MD','2MS','2MX']:
                tmp_match_data['position'].append(row)

            # if skip_parent:
            #     # Don't consider cells outside of tournament, league, or flex format
            #     continue

            if in_player_names & in_league & (not row.upper() == 'POSITION OF PLAY'):
                if row in ['W', 'L']:
                    in_player_names = False
                    names_iter = 0

                    if len(tmp_names) == 1:
                        tmp_match_data['player'].append(tmp_names[0])
                        tmp_match_data['partner'].append(np.nan)
                        tmp_match_data['opponent'].append(np.nan)
                        tmp_match_data['opp_partner'].append(np.nan)
                    elif len(tmp_names) == 2:
                        tmp_match_data['player'].append(tmp_names[0])
                        tmp_match_data['partner'].append(np.nan)
                        tmp_match_data['opponent'].append(tmp_names[1])
                        tmp_match_data['opp_partner'].append(np.nan)
                    elif len(tmp_names) == 4:
                        tmp_match_data['player'].append(tmp_names[0])
                        tmp_match_data['partner'].append(tmp_names[1])
                        tmp_match_data['opponent'].append(tmp_names[2])
                        tmp_match_data['opp_partner'].append(tmp_names[3])
                    tmp_names = []
                    continue
                tmp_names.append(row)
                names_iter += 1

            elif in_player_names & in_tournament & (row not in tournament_rounds):
                if row in ['W', 'L', 'N/A']:
                    in_player_names = False
                    names_iter = 0
                    if len(tmp_names) == 0:
                        tmp_match_data['player'].append(np.nan)
                        tmp_match_data['partner'].append(np.nan)
                        tmp_match_data['opponent'].append(np.nan)
                        tmp_match_data['opp_partner'].append(np.nan)
                        tmp_match_data['position'].append(np.nan)
                    if len(tmp_names) == 1:
                        tmp_match_data['player'].append(player_name)
                        tmp_match_data['partner'].append(np.nan)
                        tmp_match_data['opponent'].append(tmp_names[0])
                        tmp_match_data['opp_partner'].append(np.nan)
                        tmp_match_data['position'].append('Singles')
                    elif len(tmp_names) == 3:
                        tmp_match_data['player'].append(player_name)
                        tmp_match_data['partner'].append(tmp_names[0])
                        tmp_match_data['opponent'].append(tmp_names[1])
                        tmp_match_data['opp_partner'].append(tmp_names[2])
                        tmp_match_data['position'].append('Doubles')
                    tmp_names = []
                    continue
                tmp_names.append(row)
                names_iter += 1
            elif in_player_names & in_flex & (row != 'RESULTS'):
                if row in ['W', 'L']:
                    in_player_names = False
                    names_iter = 0

                    if len(tmp_names) == 2:
                        tmp_match_data['player'].append(tmp_names[0])
                        tmp_match_data['partner'].append(np.nan)
                        tmp_match_data['opponent'].append(tmp_names[1])
                        tmp_match_data['opp_partner'].append(np.nan)
                        tmp_match_data['position'].append('Singles')
                    elif len(tmp_names) == 4:
                        tmp_match_data['player'].append(tmp_names[0])
                        tmp_match_data['partner'].append(tmp_names[1])
                        tmp_match_data['opponent'].append(tmp_names[2])
                        tmp_match_data['opp_partner'].append(tmp_names[3])
                        tmp_match_data['position'].append('Doubles')
                    tmp_names = []
                    continue
                tmp_names.append(row)
                names_iter += 1

        # Make sure there's an equal value of each match element in each cell, else continue
        skip_cell = False
        max_len = len(tmp_match_data['format'])
        for k in tmp_match_data:
            if len(tmp_match_data[k]) != max_len:
                skip_cell = True
                break
        if skip_cell:
            continue

        # Append match data to main match dictionary
        for k in match_data:
            match_data[k].extend(tmp_match_data[k])



    return pd.DataFrame(match_data)



def parse_match_data(match_cells, player_name):
    match_data = {
        'format': [],
        'league': [],
        'level': [],
        'match_number': [],
        'round': [],
        'date': [],
        'location': [],
        'position': [],
        'player': [],
        'partner': [],
        'opponent': [],
        'opp_partner': [],
        'outcome': [],
        'score': []
    }

    base_rounds = ['R64', 'R32', 'R16', 'QF', 'SF', 'F']
    tournament_rounds = base_rounds + ['C-' + x for x in base_rounds]
    tournament_rounds += ['E-' + x for x in base_rounds]
    tournament_rounds += ['N-' + x for x in base_rounds]
    tournament_rounds += ['V-' + x for x in base_rounds]
    tournament_rounds += ['PL-' + x for x in base_rounds]
    tournament_rounds += ['W-' + x for x in base_rounds]
    tournament_rounds += ['S-' + x for x in base_rounds]
    tournament_rounds += ['SW-' + x for x in base_rounds]
    tournament_rounds += ['SE-' + x for x in base_rounds]
    tournament_rounds += ['NW-' + x for x in base_rounds]
    tournament_rounds += [x + '-Q' for x in tournament_rounds]
    tournament_rounds += ['Round 1', 'Round 2', 'Round 3', 'Round 4', 'Round 5']

    names_iter = 0
    in_player_names = False
    tmp_names = []
    in_tournament = False
    in_flex = False
    in_league = False

    for i, row in enumerate(match_cells[0].text.split('\n')):
        if '|' in row:
            split_data = row.split(' | ')
            if len(split_data) == 6:
                match_data['format'].append('league')
                match_data['level'].append(float(split_data[2].split(' ')[1]))
                match_data['location'].append(split_data[4])
                date_str = split_data[-1]
                match_data['date'].append(dt.datetime.strptime(date_str, "%B %d, %Y").date())
                match_data['league'].append(split_data[1])
                match_data['round'].append(np.nan)

                in_league = True
                in_tournament = False
                in_flex = False

            if len(split_data) == 5:
                match_data['format'].append('league')
                match_data['level'].append(float(split_data[2].split(' ')[1]))
                match_data['location'].append(np.nan)
                date_str = split_data[-1]
                match_data['date'].append(dt.datetime.strptime(date_str, "%B %d, %Y").date())
                match_data['league'].append(split_data[1])
                match_data['round'].append(np.nan)

                in_league = True
                in_tournament = False
                in_flex = False

            elif len(split_data) == 4:
                in_league = False
                in_tournament = True
                in_flex = False
            elif len(split_data) == 2:
                match_data['format'].append('flex')
                match_data['location'].append(np.nan)
                date_str = split_data[-1]
                match_data['date'].append(dt.datetime.strptime(date_str, "%B %d, %Y").date())
                match_data['league'].append(np.nan)
                match_data['level'].append(np.nan)
                match_data['round'].append(np.nan)

                in_league = False
                in_flex = True
                in_tournament = False
        # elif re.search(r'\b\d{4}\b', row):
        #     match_data['league'].append(row)
        elif 'match #' in row.lower():
            # Make fill missing cells in previous match with nan
            expected_items = len(match_data['match_number'])
            for k in match_data.keys():
                if len(match_data[k]) != expected_items:
                    match_data[k].append(np.nan)
            match_data['match_number'].append(row)
        elif in_league & (row.upper() == 'POSITION OF PLAY'):
            in_player_names = True
        elif in_flex & (row.upper() == 'RESULTS'):
            in_player_names = True
        elif in_tournament & (row in tournament_rounds):
            in_player_names = True
            match_data['round'].append(row)
            match_data['location'].append(np.nan)
            match_data['date'].append(np.nan)
            match_data['league'].append(np.nan)
            match_data['match_number'].append(np.nan)
            match_data['format'].append('tournament')
            match_data['level'].append(np.nan)

        elif (row in ('W', 'L')) | ((row == 'N/A') & in_player_names):
            match_data['outcome'].append(row)
        elif (((re.search(r"\(\d{2,}-\d{2,}\)|\b\d-\d\b", row) is not None) & ('NTRP' not in row)) |
              ('wd.' in row.lower()) |
              (re.search(r"\bW\d\b", row) is not None) |
              ((re.search(r"\bN/A\b", row) is not None) & (not in_player_names)) |
              ((re.search(r"\bDEF\b", row) is not None)) |
              ((re.search(r"\bWOWO\b", row) is not None)) |
              ((re.search(r"\bOA\b", row) is not None)) |
              ((re.search(r"\bWO\b", row) is not None)) |
              (re.search(r"\bD\d\b", row) is not None)):
            match_data['score'].append(row)
        elif row in ['1S', '2S', '3S', '1D', '2D', '3D','1MD','1MS','1MX','2MD','2MS','2MX', '#1 Singles','#1 Doubles']:
            match_data['position'].append(row)

        if in_player_names & in_league & (not row.upper() == 'POSITION OF PLAY'):
            if row in ['W', 'L']:
                in_player_names = False
                names_iter = 0

                if len(tmp_names) == 1:
                    match_data['player'].append(tmp_names[0])
                    match_data['partner'].append(np.nan)
                    match_data['opponent'].append(np.nan)
                    match_data['opp_partner'].append(np.nan)
                elif len(tmp_names) == 2:
                    match_data['player'].append(tmp_names[0])
                    match_data['partner'].append(np.nan)
                    match_data['opponent'].append(tmp_names[1])
                    match_data['opp_partner'].append(np.nan)
                elif len(tmp_names) == 4:
                    match_data['player'].append(tmp_names[0])
                    match_data['partner'].append(tmp_names[1])
                    match_data['opponent'].append(tmp_names[2])
                    match_data['opp_partner'].append(tmp_names[3])
                tmp_names = []
                continue
            tmp_names.append(row)
            names_iter += 1

        elif in_player_names & in_tournament & (row not in tournament_rounds):
            if row in ['W', 'L', 'N/A']:
                in_player_names = False
                names_iter = 0
                if len(tmp_names) == 0:
                    match_data['player'].append(np.nan)
                    match_data['partner'].append(np.nan)
                    match_data['opponent'].append(np.nan)
                    match_data['opp_partner'].append(np.nan)
                    match_data['position'].append(np.nan)
                if len(tmp_names) == 1:
                    match_data['player'].append(player_name)
                    match_data['partner'].append(np.nan)
                    match_data['opponent'].append(tmp_names[0])
                    match_data['opp_partner'].append(np.nan)
                    match_data['position'].append('Singles')
                elif len(tmp_names) == 3:
                    match_data['player'].append(player_name)
                    match_data['partner'].append(tmp_names[0])
                    match_data['opponent'].append(tmp_names[1])
                    match_data['opp_partner'].append(tmp_names[2])
                    match_data['position'].append('Doubles')
                tmp_names = []
                continue
            tmp_names.append(row)
            names_iter += 1
        elif in_player_names & in_flex & (row != 'RESULTS'):
            if row in ['W', 'L']:
                in_player_names = False
                names_iter = 0

                if len(tmp_names) == 2:
                    match_data['player'].append(tmp_names[0])
                    match_data['partner'].append(np.nan)
                    match_data['opponent'].append(tmp_names[1])
                    match_data['opp_partner'].append(np.nan)
                    match_data['position'].append('Singles')
                elif len(tmp_names) == 4:
                    match_data['player'].append(tmp_names[0])
                    match_data['partner'].append(tmp_names[1])
                    match_data['opponent'].append(tmp_names[2])
                    match_data['opp_partner'].append(tmp_names[3])
                    match_data['position'].append('Doubles')
                tmp_names = []
                continue
            tmp_names.append(row)
            names_iter += 1

    return pd.DataFrame(match_data)

def login(url, USERNAME, PASSWORD):
    driver = webdriver.Chrome()
    driver.get(
        url)  # replace with tennis link league page

    wait = WebDriverWait(driver, 60)

    username_input = wait.until(EC.presence_of_element_located((By.ID, "username")))
    password_input = driver.find_element(By.ID, "password")

    username_input.send_keys(USERNAME)
    password_input.send_keys(PASSWORD)

    # Wait until the visible button is clickable
    login_button = wait.until(
        EC.element_to_be_clickable((By.CSS_SELECTOR, "button[data-action-button-primary='true']"))
    )

    driver.execute_script("arguments[0].click();", login_button)  # safer than .click()

    wait.until(EC.presence_of_element_located((By.CSS_SELECTOR, "#TeamSummary a")))

    print("✅ Logged in successfully")
    return driver


def get_list_of_players_with_missing_wtns(dfp, df_matches):
    """Get all WTNs for all opponents in match history where we have no date"""
    # Drop invalid match types
    # Patterns to exclude
    patterns = ["WD\\.", "W0W0", "TM ", "RJ ", "RI ", "RET ", "DEF", "OA", "RC ",
                "GEPTA/DUARTE/TRILEVEL/3.5-4.5M", "W[1-9]"]

    # Combine into one regex
    regex = '|'.join(patterns)

    # Keep rows that DO NOT match any pattern
    df_matches = df_matches[~df_matches['score'].str.contains(regex, regex=True, na=False)]

    # Flag Singles vs Doubles
    def get_line_type(x):
        if pd.isna(x):
            return np.nan
        if 'S' in x:
            return 'Singles'
        else:
            return 'Doubles'

    df_matches['position_type'] = df_matches.position.map(get_line_type)

    # Add Player Data
    dfp_singles = dfp[['player_name', 'singles_wtn_rating']].rename(columns={'singles_wtn_rating': 'wtn'})
    dfp_doubles = dfp[['player_name', 'doubles_wtn_rating']].rename(columns={'doubles_wtn_rating': 'wtn'})

    dfp_singles['position_type'] = 'Singles'
    dfp_doubles['position_type'] = 'Doubles'

    wtns = pd.concat([dfp_singles, dfp_doubles])

    dfm2 = df_matches.copy()
    iters = ['player', 'partner', 'opponent', 'opp_partner']
    for field in iters:
        dfm2 = dfm2.merge(wtns.rename(columns={'player_name': field, 'wtn': f'{field}_wtn'}),
                          on=[field, 'position_type'], how='left')

    # Get list of players with missing with WTNs
    missing_opponents = dfm2.loc[
        pd.isna(dfm2.opponent_wtn) & ~(pd.isna(dfm2.opponent)), 'opponent'].unique().tolist()
    missing_partners = dfm2.loc[pd.isna(dfm2.partner_wtn) & ~(pd.isna(dfm2.partner)), 'partner'].unique().tolist()
    missing_opp_partners = dfm2.loc[
        pd.isna(dfm2.opp_partner_wtn) & ~(pd.isna(dfm2.opp_partner)), 'opp_partner'].unique().tolist()

    total_missing_players = sorted(set(missing_opponents + missing_partners + missing_opp_partners))

    df_missing = pd.DataFrame(total_missing_players, columns=['missing_players'])

    df_missing['usta_id'] = np.nan
    df_missing[
        ['singles_wtn_rating', 'doubles_wtn_rating', 'singles_wtn_confidence', 'doubles_wtn_confidence']] = np.nan
    df_missing['refresh_date'] = np.nan
    df_missing.to_csv('assets/raw_players_missing_wtns.csv', index=False)

    return df_missing


def fill_missing_wtns(driver, df, output_filepath='assets/all_players_wtns.csv'):
    n_players = df.shape[0]
    refresh_date = dt.datetime.today().date()
    for i in df.index:
        player_name = df.loc[i].missing_players

        # if df.iloc[i, 1:].isna().sum() != 5:
        #     print(f'{player_name} already logged. Skipping.')
        #     continue

        uaid = df.loc[i].usta_id
        if pd.isna(uaid):
            player_uaid = None
        else:
            player_uaid = uaid

        print(f'{i}/{n_players}: {player_name}')
        try:
            wtn = get_player_wtns(driver, player_name, None, player_uaid)
        except:
            print(f"Can't find profile for {player_name}")
            continue

        if len(wtn) == 2:
            df.loc[i, 'singles_wtn_rating'] = wtn[0][1]
            df.loc[i, 'doubles_wtn_rating'] = wtn[1][1]
            df.loc[i, 'singles_wtn_confidence'] = wtn[0][2]
            df.loc[i, 'doubles_wtn_confidence'] = wtn[1][2]
        elif len(wtn) == 1:
            if wtn[0][0] == 'WTN SINGLES':
                df.loc[i, 'singles_wtn_rating'] = wtn[0][1]
                df.loc[i, 'doubles_wtn_rating'] = np.nan
                df.loc[i, 'singles_wtn_confidence'] = wtn[0][2]
                df.loc[i, 'doubles_wtn_confidence'] = np.nan
            else:
                df.loc[i, 'singles_wtn_rating'] = np.nan
                df.loc[i, 'doubles_wtn_rating'] = wtn[0][1]
                df.loc[i, 'singles_wtn_confidence'] = np.nan
                df.loc[i, 'doubles_wtn_confidence'] = wtn[0][2]
        else:
            df.loc[i, 'singles_wtn_rating'] = np.nan
            df.loc[i, 'doubles_wtn_rating'] = np.nan
            df.loc[i, 'singles_wtn_confidence'] = np.nan
            df.loc[i, 'doubles_wtn_confidence'] = np.nan

        df.loc[i, 'refresh_date'] = refresh_date

        # Get USTA ID if it doesn't exist
        if pd.isna(df.loc[i].usta_id):
            url = driver.current_url
            pattern = r"uaid=(\d+)"
            match = re.search(pattern, url)

            if match:
                uaid = match.group(1)
                df.loc[i, 'usta_id'] = int(uaid)



    df.to_csv(output_filepath, index=False)