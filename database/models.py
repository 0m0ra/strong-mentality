from sqlalchemy import Column, Integer, String, Float, Boolean, DateTime, ForeignKey, JSON, UniqueConstraint
from datetime import datetime
from .base import Base


class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(128), nullable=True)
    age = Column(Integer, nullable=True)
    gender = Column(String(20), nullable=True)
    city = Column(String(100), nullable=True)
    bio = Column(String(500), nullable=True)
    photos = Column(JSON, default=list)
    rating = Column(Float, default=50.0)
    primary_rating = Column(Float, default=50.0)
    behavioral_rating = Column(Float, default=50.0)
    likes_received = Column(Integer, default=0)
    skips_received = Column(Integer, default=0)
    matches = Column(Integer, default=0)
    dialogs_started = Column(Integer, default=0)
    referrals_count = Column(Integer, default=0)
    preferred_gender = Column(String(20), nullable=True)
    preferred_city = Column(String(100), nullable=True)
    min_age = Column(Integer, nullable=True)
    max_age = Column(Integer, nullable=True)
    last_active_at = Column(DateTime, default=datetime.utcnow)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class Like(Base):
    __tablename__ = "likes"
    __table_args__ = (UniqueConstraint("from_user_id", "to_user_id", name="uq_likes_pair"),)
    id = Column(Integer, primary_key=True, index=True)
    from_user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"))
    to_user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"))
    created_at = Column(DateTime, default=datetime.utcnow)


class Skip(Base):
    __tablename__ = "skips"
    __table_args__ = (UniqueConstraint("from_user_id", "to_user_id", name="uq_skips_pair"),)
    id = Column(Integer, primary_key=True, index=True)
    from_user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"))
    to_user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"))
    created_at = Column(DateTime, default=datetime.utcnow)


class Match(Base):
    __tablename__ = "matches"
    __table_args__ = (UniqueConstraint("user1_id", "user2_id", name="uq_matches_pair"),)
    id = Column(Integer, primary_key=True, index=True)
    user1_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"))
    user2_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"))
    dialog_started = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)