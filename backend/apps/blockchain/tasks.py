import logging
from celery import shared_task
from apps.blockchain.models import BlockchainBlock
from apps.blockchain.services import MerkleAnchorService

logger = logging.getLogger(__name__)

@shared_task(name="blockchain.anchor_ledger_to_polygon")
def anchor_ledger_to_polygon():
    """Takes un-anchored blocks and writes their Merkle root to Polygon."""
    unanchored_blocks = BlockchainBlock.objects.filter(polygon_tx_hash__isnull=True)
    
    if not unanchored_blocks.exists():
        logger.info("No new blocks to anchor.")
        return "No new blocks to anchor"

    hashes = list(unanchored_blocks.values_list("block_hash", flat=True))
    
    try:
        anchor_block = MerkleAnchorService.anchor(hashes)
        unanchored_blocks.update(polygon_tx_hash=anchor_block.polygon_tx_hash)
        logger.info(f"Successfully anchored {len(hashes)} blocks in tx: {anchor_block.polygon_tx_hash}")
        return f"Anchored in tx: {anchor_block.polygon_tx_hash}"
    except Exception as e:
        logger.error(f"Failed to anchor blocks to Polygon: {str(e)}")
        raise
