"""
Background sync scheduler.
Runs a daemon thread that periodically checks for users
with auto-sync enabled and performs job sync for them.
"""
import threading
import time
from datetime import datetime, timedelta


_scheduler_thread = None


def start_sync_scheduler(app):
    global _scheduler_thread
    if _scheduler_thread and _scheduler_thread.is_alive():
        return

    def run():
        while True:
            time.sleep(60)  # Check every minute
            with app.app_context():
                try:
                    _check_and_sync()
                except Exception as e:
                    print(f'Sync scheduler error: {e}')

    _scheduler_thread = threading.Thread(target=run, daemon=True, name='sync-scheduler')
    _scheduler_thread.start()
    print(' * Background sync scheduler started')


def _check_and_sync():
    from app import db
    from app.models.platform import (SyncSettings, PlatformCredential,
                                     SearchTag, SyncedJob)
    from app.services.platform_browser import sync_jobs_for_tags

    now = datetime.utcnow()
    settings_list = SyncSettings.query.filter_by(auto_sync_enabled=True).all()

    for ss in settings_list:
        # Skip if synced recently within the interval
        if ss.last_synced_at:
            next_sync = ss.last_synced_at + timedelta(minutes=ss.sync_interval_minutes)
            if now < next_sync:
                continue

        user_id = ss.user_id
        credentials = PlatformCredential.query.filter_by(user_id=user_id).all()
        creds_dict = {c.platform: c for c in credentials}
        if not creds_dict:
            continue

        tags = SearchTag.query.filter_by(user_id=user_id, is_active=True).all()
        if not tags:
            continue

        print(f' * Auto-sync starting for user {user_id}')

        try:
            # Auto-sync fetches ALL pages (max_pages=0 = unlimited)
            new_jobs_data = sync_jobs_for_tags(user_id, tags, creds_dict,
                                                max_pages=0)

            # In-memory dedup set for fast duplicate detection
            seen_keys = set()
            existing_jobs = SyncedJob.query.filter_by(user_id=user_id).with_entities(
                SyncedJob.platform, SyncedJob.title, SyncedJob.company
            ).all()
            for ej in existing_jobs:
                seen_keys.add((ej.platform, ej.title, ej.company))

            added = 0
            for job_data in new_jobs_data:
                job_key = (job_data['platform'], job_data['title'], job_data['company'])
                if job_key in seen_keys:
                    continue

                seen_keys.add(job_key)
                db.session.add(SyncedJob(**job_data))
                added += 1

            for cred in credentials:
                cred.last_synced_at = now

            ss.last_synced_at = now
            db.session.commit()
            print(f' * Auto-sync complete for user {user_id}: {added} new jobs')

        except Exception as e:
            db.session.rollback()
            print(f' * Auto-sync failed for user {user_id}: {e}')
