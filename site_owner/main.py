"""Start the public website and the owner bot on one hosting service."""
import logging, os, threading
import website, club_bot, match_sync
from setup_db import init
from http.server import ThreadingHTTPServer
def main():
    if not club_bot.TOKEN or not club_bot.ADMINS:
        raise SystemExit('Set CLUB_BOT_TOKEN and ADMIN_IDS.')
    for key in ('TFCA_SYNC_KEY','TFCA_COACH_KEY','TFCA_ADMIN_PASSWORD'):
        if len(os.getenv(key,''))<16:raise SystemExit('Set '+key+' (at least 16 characters).')
    if os.environ['TFCA_SYNC_KEY']==os.environ['TFCA_COACH_KEY']:raise SystemExit('Use different API keys.')
    init();website.init_media()
    server=ThreadingHTTPServer(('0.0.0.0',int(os.getenv('PORT','8080'))),website.Handler)
    match_sync.start(website.DB)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    try:club_bot.main()
    finally:server.shutdown();server.server_close()
if __name__=='__main__':
    logging.basicConfig(level=logging.INFO);main()
