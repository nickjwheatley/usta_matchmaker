import time
import configparser
import pandas as pd
import os
import datetime as dt
import numpy as np
import re
from pipeline.scrape_data import (get_all_teams_and_players, parse_match_data_v2, get_player_match_history, login,
                                  get_player_wtns, get_list_of_players_with_missing_wtns, fill_missing_wtns)

from pipeline.clean_data import clean_data

# Get login info
config = configparser.ConfigParser()
config.read("assets/SECRETS.ini")

USERNAME = config['credentials']["username"]
PASSWORD = config['credentials']["password"]

SEASON = 'spring_2026'
TARGET_LEVEL = 3.5

# Run Inputs
# player_data_filepath = 'assets/raw_all_players_spring_2026_35.csv'
# match_data_filepath = 'assets/raw_all_matches_histories_spring_2026_35.csv'
player_data_filepath = f'assets/raw_all_players_{SEASON}_{str(TARGET_LEVEL)}.csv'
match_data_filepath = f'assets/raw_all_matches_histories_{SEASON}_{str(TARGET_LEVEL)}.csv'

FORCE_REFRESH_PLAYER_DATA = True
FORCE_REFRESH_ALL_WTNS = False # All players including those outside of league
FORCE_REFRESH_MATCH_DATA = True


league_url = "https://tennislink.usta.com/Leagues/Main/StatsAndStandings.aspx?t=R-3#&&s=w824NFtIC_HYgVsjUasdIyQ5IBA0o5iE0"
# league_url = 'https://tennislink.usta.com/Leagues/Main/StatsAndStandings.aspx?t=R-3#&&s=w824NFtIC_E0UxN95ghwJ4CTKtBHRe7F0'

driver = login(league_url, USERNAME, PASSWORD)

if os.path.exists(player_data_filepath) & (not FORCE_REFRESH_PLAYER_DATA):
    df = pd.read_csv(player_data_filepath)
else:
    player_data = get_all_teams_and_players(driver, wait_time=2)
    df = pd.DataFrame(player_data)
    df['singles_wtn_rating'] = np.nan
    df['doubles_wtn_rating'] = np.nan
    df['singles_wtn_confidence'] = ''
    df['doubles_wtn_confidence'] = ''
    df['refresh_date'] = dt.datetime.today().date()

    df.columns = df.columns.str.lower()

    df['player_name'] = df.player_name.str.upper()

    df.to_csv(player_data_filepath, index=False)
    print("✅ Players logged successfully")

if os.path.exists(match_data_filepath) & (not FORCE_REFRESH_MATCH_DATA):
    df_match_history = pd.read_csv(match_data_filepath)
else:
    df_match_history = None

# Fill missing uaids with logged ids
if os.path.exists('assets/logged_uaids.csv'):
    df_id = pd.read_csv('assets/logged_uaids.csv').set_index(['player_name','city'])
    df.set_index(['player_name','city'], inplace=True)
    df = df.fillna(df_id).reset_index()

# Get player match history and parse outcomes
match_histories = []
logged_players = []

n_players = df.shape[0]
for i in df.index:
    player_name = df.loc[i].player_name.upper()

    if not FORCE_REFRESH_MATCH_DATA:
        if (player_name in df_match_history.player.str.upper().values):
            print(f'{player_name} already logged. Skipping.')
            continue

    player_city = df.loc[i].city
    uaid = df.loc[i].usta_id
    if pd.isna(uaid):
        player_uaid = None
    else:
        player_uaid = uaid

    print(f'{i}/{n_players}: {player_name}')
    try:
        wtn = get_player_wtns(driver, player_name, player_city, player_uaid)
    except:
        print(f"Can't find profile for {player_name}")
        continue


    if len(wtn) == 2:
        df.loc[i,'singles_wtn_rating'] = wtn[0][1]
        df.loc[i,'doubles_wtn_rating'] = wtn[1][1]
        df.loc[i,'singles_wtn_confidence'] = wtn[0][2]
        df.loc[i,'doubles_wtn_confidence'] = wtn[1][2]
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

    # Get USTA ID if it doesn't exist
    if pd.isna(df.loc[i].usta_id):
        url = driver.current_url
        pattern = r"uaid=(\d+)"
        match = re.search(pattern, url)

        if match:
            uaid = match.group(1)
            df.loc[i, 'usta_id'] = int(uaid)

    match_cells = get_player_match_history(driver, player_name)
    # try:
    match_history = parse_match_data_v2(match_cells, player_name)
    match_histories.append(match_history)
    # except:
    #     print(f'UNABLE TO PULL MATCH HISTORY FOR {player_name.upper()}')

df_match_history_new = pd.concat(match_histories)



if not FORCE_REFRESH_MATCH_DATA:
    df_match_history_combined = pd.concat([df_match_history, df_match_history_new]).drop_duplicates()
    df_match_history_combined.date = pd.to_datetime(df_match_history_combined.date)
else:
    df_match_history_combined = df_match_history_new.copy()

# Ensure player names are upper-case
for col in ['player','partner','opponent','opp_partner']:
    df_match_history_combined[col] = df_match_history_combined[col].str.upper()

df['player_name'] = df['player_name'].str.upper()

# Log Results
df_match_history_combined.to_csv(match_data_filepath, index=False)
df.to_csv(player_data_filepath, index=False)

df_ids = df[['player_name','city','usta_id']].dropna(subset=['usta_id']).drop_duplicates()
df_ids.to_csv('assets/logged_uaids.csv',index=False)

# Get players with missing wtns fleet
if FORCE_REFRESH_ALL_WTNS:
    df_missing_wtns = get_list_of_players_with_missing_wtns(df, df_match_history_combined)
    df_player_wtns = fill_missing_wtns(driver, df_missing_wtns,
                                       output_filepath=f'assets/all_players_wtns_{str(TARGET_LEVEL).replace('.','')}.csv')
else:
    df_player_wtns = pd.read_csv(f'assets/all_players_wtns_{str(TARGET_LEVEL).replace('.','')}.csv')

# Clean data
df_output = clean_data(df, df_match_history_combined, TARGET_LEVEL, SEASON)