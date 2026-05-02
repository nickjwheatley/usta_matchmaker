import time
import pandas as pd
from selenium.webdriver.common.by import By
from selenium.common.exceptions import NoSuchElementException

def scrape_usta_matches(driver, main_player):
    """
    Scrape USTA match results (league + tournaments) from an already-loaded driver.

    Parameters
    ----------
    driver : selenium webdriver (already navigated to the player's Results page)
    main_player : str
        Player name to assign for tournament rows where not explicitly shown.

    Returns
    -------
    pandas.DataFrame
    """

    # ============================================================
    # CLICK "SEE MORE" ONCE AND SCROLL
    # ============================================================
    try:
        see_more = driver.find_element(By.XPATH, "//button[contains(., 'See More')]")
        driver.execute_script("arguments[0].scrollIntoView(true);", see_more)
        time.sleep(0.8)
        see_more.click()
        time.sleep(1.5)
    except Exception:
        pass  # No See More available

    driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
    time.sleep(1)

    # ============================================================
    # COLLECT ALL MATCH CONTAINERS (they all share same id)
    # ============================================================
    containers = driver.find_elements(By.XPATH, "//div[@id='container-a622460ba7']")

    records = []

    # ============================================================
    # PARSE EACH MATCH CONTAINER
    # ============================================================
    for cont in containers:

        # -------- Determine if league or tournament --------
        header_el = cont.find_elements(By.XPATH, ".//p/b")
        header_text = header_el[0].text.strip() if header_el else ""

        # League example: "Match #1011387701"
        # Tournament example: "Match #Level 6 - Chandler Fall Classic"
        is_league = header_text.startswith("Match #") and header_text[7:].isdigit()
        match_number = header_text if is_league else header_text.replace("Match #", "").strip()

        format_type = "league" if is_league else "tournament"

        # -------- Extract subtext block for meta info --------
        subtext = cont.find_elements(By.XPATH, ".//div[contains(@class,'v-grid-cell__subtext')]//span")
        subtext_text = subtext[0].text if subtext else ""

        # League subtext example:
        #   Flight Adult 18&Over | Subflight ... | Level 3.5 | Captain: ...
        # Tournament subtext example:
        #   Flight MD 3.5 | First Match Losers Consolation | Level 6 | November 21 - November 23, 2025

        level = None
        date = None
        location = None
        league_name = None

        # -------- League: Extract league name and metadata --------
        if is_league:
            # League name is the clickable <a> one level above
            league_a = cont.find_elements(By.XPATH, ".//a[contains(@href, '#')]")
            league_name = league_a[0].text.strip() if league_a else None

            # Extract level
            if "Level " in subtext_text:
                try:
                    level = subtext_text.split("Level")[1].split("|")[0].strip()
                except:
                    level = None

            # Extract location/date line
            location_date_el = cont.find_elements(By.XPATH, ".//div[contains(@class,'v-grid-cell__content')]/p")
            if location_date_el:
                # This line often looks like:
                #   Mountain View Tennis Center | November 20, 2025
                line = location_date_el[-1].text.strip()
                if "|" in line:
                    location, date = [x.strip() for x in line.split("|", 1)]

        # -------- Tournament: Extract meta fields --------
        else:
            # Level
            if "Level" in subtext_text:
                try:
                    level = subtext_text.split("Level")[1].split("|")[0].strip()
                except:
                    level = None

            # Dates (last pipe section)
            if "|" in subtext_text:
                last = subtext_text.split("|")[-1].strip()
                if any(month in last for month in
                       ["January","February","March","April","May","June","July","August","September","October","November","December"]):
                    date = last

            league_name = match_number  # for tournaments use event title
            location = None

        # ============================================================
        # PARSE MATCH ROWS (league or tournament table layout)
        # ============================================================
        rows = cont.find_elements(By.XPATH, ".//div[contains(@class,'v-grid__row') and not(contains(@class,'header'))]")

        for row in rows:
            # ROUND (league often has no round)
            round_cell = row.find_elements(By.XPATH, ".//div[contains(@role,'cell')]//p")
            round_val = round_cell[0].text.strip() if round_cell else None
            if is_league:
                # League "round" is not used; use None
                round_val = None

            # Partner & Opponents
            partner = None
            opponents = []
            opp_partner = None

            # Partner cell (if exists)
            partner_cell = row.find_elements(By.XPATH, ".//div[contains(@role,'cell')]//div[contains(@class,'simple-cell')]//a")
            if partner_cell:
                partner = partner_cell[0].text.strip()

            # Opponents cell
            opp_cells = row.find_elements(By.XPATH, ".//div[contains(@class,'v-grid-cell__array-content-wrapper')]//p")
            if opp_cells:
                opponents = [x.text.strip() for x in opp_cells]

            # Singles / doubles logic
            if len(opponents) == 1:
                opponent = opponents[0]
                opp_partner = None
            elif len(opponents) >= 2:
                opponent = opponents[0]
                opp_partner = opponents[1]
            else:
                opponent = None

            # Outcome
            outcome_el = row.find_elements(By.XPATH, ".//div[contains(@role,'cell')]//p")
            outcome = None
            score = None

            if outcome_el:
                texts = [x.text.strip() for x in outcome_el]
                # Find W/L
                if "W" in texts:
                    outcome = "W"
                elif "L" in texts:
                    outcome = "L"

                # Find score (#-# pattern, including W3 formats)
                for t in texts:
                    if any(char.isdigit() for char in t):
                        score = t

            # Position of play (league only)
            pos_el = row.find_elements(By.XPATH, ".//div[contains(@class,'Position') or contains(.,'Position')]//p")
            position = pos_el[0].text.strip() if pos_el else None
            if not is_league:
                position = "Singles" if partner is None else "Doubles"

            # Determine player name
            player_name = main_player

            # Tournament rows list the player inside the cell sometimes
            # If row explicitly lists player again, you could detect it here.

            record = {
                "format": format_type,
                "league": league_name,
                "team": None if not is_league else league_name,
                "level": level,
                "match_number": match_number,
                "round": round_val,
                "date": date,
                "location": location,
                "position": position,
                "player": player_name,
                "partner": partner,
                "opponent": opponent,
                "opp_partner": opp_partner,
                "outcome": outcome,
                "score": score
            }

            records.append(record)

    # ============================================================
    # RETURN DATAFRAME
    # ============================================================
    df = pd.DataFrame(records)
    return df
