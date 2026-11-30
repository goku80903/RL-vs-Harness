"""Trajectory -> training data. *** STUDENT IMPLEMENTATION FILE ***

The heart of the data pipeline: turning a multi-turn episode into stitched
token sequences with correct masking, logprob alignment, and advantage
broadcasting. Read the TokenSequence docstring in `scottyrl/types.py`
carefully before starting, especially the off-by-one: position j of
mask/logprobs/advantages describes the *target* token tokens[j+1].

Implement the three functions below. You may add private helpers in this
file, but these signatures must not change.
"""

from __future__ import annotations

from scottyrl.types import TokenSequence, Trajectory


def extension_suffix(accumulated: list[int], prompt_tokens: list[int]) -> list[int] | None:
    """Check the sequence-extension property between an accumulated token
    sequence and the next call's prompt.

    Contract: if `accumulated` is a (non-strict) prefix of `prompt_tokens`,
    return the remaining suffix of `prompt_tokens` (the tokens of the newly
    rendered tail: turn markers, environment observation, generation prompt;
    may be empty). Otherwise return None: the extension is broken and the
    caller must start a new sequence.

    Examples:
        extension_suffix([1, 2, 3], [1, 2, 3, 9, 9]) -> [9, 9]
        extension_suffix([1, 2, 3], [1, 2, 3])       -> []
        extension_suffix([1, 2, 3], [1, 9, 3, 4])    -> None
        extension_suffix([1, 2, 3], [1, 2])          -> None
        extension_suffix([], [1, 2])                 -> [1, 2]  (an empty sequence is a prefix of anything)
    """
    if len(accumulated) > len(prompt_tokens): 
        return None
    same = 0
    for iter, val in enumerate(accumulated):
        if val == prompt_tokens[iter]: 
            same += 1
        else: 
            break 
    if same == len(accumulated): 
        return prompt_tokens[same:]
    return None



def stitch_trajectory(traj: Trajectory) -> list[TokenSequence]:
    """Stitch an episode's LLM calls into training sequences.

    Output contract:
      - Walk the calls in order, maintaining one growing token sequence of
        context tokens (prompt + rendered env observations) interleaved with
        completion tokens. A call whose prompt extends the sequence built so
        far continues it: only the new context suffix is appended before the
        call's completion. A call that breaks the extension property ends the
        current sequence and starts a new one from that call's full prompt.
      - In every emitted TokenSequence: mask is 1 at exactly the target
        positions whose token came from a completion; logprobs carries the
        sampling logprob at those positions and 0.0 everywhere else;
        advantages is all zeros at this stage.
      - Never emit a sequence with fewer than 2 tokens or with no action
        (mask == 1) positions; there would be nothing to train on.

    Example -- two calls whose prompts extend:
        call 0: prompt=[10, 11], completion=[20, 21], logprobs=[-0.2, -0.3]
        call 1: prompt=[10, 11, 20, 21, 30], completion=[40], logprobs=[-0.4]

    Before call 1, the accumulated sequence is [10, 11, 20, 21], so only
    prompt suffix [30] is appended. The single result is:

        tokens     = [10, 11, 20, 21, 30, 40]
        targets    =      [11, 20, 21, 30, 40]  (= tokens[1:])
        mask       =      [ 0,  1,  1,  0,  1]
        logprobs   =      [0.0, -0.2, -0.3, 0.0, -0.4]
        advantages =      [0.0, 0.0, 0.0, 0.0, 0.0]

    Example -- the second prompt breaks the extension property:
        call 0: prompt=[10, 11], completion=[20, 21]
        call 1: prompt=[10, 11, 30], completion=[40]

    Since [10, 11, 20, 21] is not a prefix of call 1's prompt, this emits two
    results. Their tokens and masks are:

        tokens=[10, 11, 20, 21], mask=[0, 1, 1]
        tokens=[10, 11, 30, 40], mask=[0, 0, 1]

    Returns: list of TokenSequence (possibly empty).
    """
    # TODO(student): implement this function.
    
    def flush_tokens(trajs, tokens, logprobs, mask): 
        if len(tokens) < 2 or sum(mask[1:]) == 0: 
            return trajs
        trajs.append(TokenSequence(tokens, mask[1:], logprobs[1:], [0.0]* (len(mask)-1))) 
        return trajs
    
    stitched_trajectories = []
    
    curr_tokens = []
    curr_logprobs = []
    curr_mask = []
    
    for call in traj.calls: 
        # Base case of the input
        prompt_tokens = call.prompt_tokens
        completion_tokens = call.completion_tokens
        completion_logprobs = call.completion_logprobs
            
        suf = extension_suffix(curr_tokens, prompt_tokens)
        
        if suf is None:
            # Purge the current result 
            
            stitched_trajectories = flush_tokens(stitched_trajectories, curr_tokens, curr_logprobs, curr_mask)
            curr_tokens = []
            curr_logprobs = []
            curr_mask = []
            new_context = prompt_tokens
        else: 
            new_context = suf 
        
        curr_tokens += new_context + completion_tokens
        curr_mask += [0]* len(new_context)  + [1]* len(completion_tokens)
        curr_logprobs += [0.0] * len(new_context) + list(completion_logprobs)
        
    stitched_trajectories = flush_tokens(stitched_trajectories, curr_tokens, curr_logprobs, curr_mask)
    return stitched_trajectories


def trajectory_to_training_sequences(traj: Trajectory, advantage: float) -> list[TokenSequence]:
    """Stitch a trajectory and broadcast a scalar advantage over its action
    tokens: every position with mask == 1 gets `advantage`, every other
    position stays 0.0. (In REINFORCE/GRPO, all tokens the policy generated
    in an episode share the episode-level advantage.)
    """
    # TODO(student): implement this function.
    stitched = stitch_trajectory(traj)
    ans = []
    for curr in stitched:
        mask = curr.mask
        curr.advantages = [it * advantage for it in mask]
        ans.append(curr)
    return ans
