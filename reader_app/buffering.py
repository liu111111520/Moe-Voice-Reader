"""Bounded, duration-based buffering; all times here are real playback seconds."""
from collections import deque

class BufferPolicy:
    LOW_SECONDS=15
    RECOVERY_SECONDS=5
    MAX_BYTES=32*1024*1024
    MAX_SEGMENTS=200

    def __init__(self):
        self.deliveries=deque(maxlen=8)
        self.stall_boost=0
        self.filling=True

    @property
    def target(self):
        return min(60,max(30+self.stall_boost,2*max(self.deliveries,default=0)+10+self.stall_boost))

    def delivered(self,seconds):
        self.deliveries.append(max(0,seconds))

    @property
    def low_water(self):
        return max(self.LOW_SECONDS,min(self.target-5,1.5*max(self.deliveries,default=0)+5))

    def stalled(self):
        self.stall_boost=min(20,self.stall_boost+10)
        self.filling=True

    def wants_more(self,seconds):
        if seconds>=self.target: self.filling=False
        elif seconds<self.low_water: self.filling=True
        return self.filling
