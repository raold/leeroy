"""The dojo: an isolated environment for training leeroy's combat policies.

Standard library only. No Torch, Gymnasium or GPU dependency belongs here until the learner milestone, and the
package never imports the live mind or voice code. The one exception is the `microsim` subpackage, an offline
simulator and learner that nothing else imports: numpy through the optional `microsim` extra, and Torch in its
trainer only.
"""

__version__ = "0.1.0"
