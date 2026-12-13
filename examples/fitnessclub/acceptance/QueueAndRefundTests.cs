namespace WebApi.Tests.AcceptanceTests;

[TestClass]
[TestCategory("Acceptance")]
internal sealed class QueueAndRefundTests : AcceptanceTest
{
    [TestMethod]
    public async Task ECA_11a_OversizedPartyStaysFirstWhenTheNextPartyFits()
    {
        var owner = await User();
        var first = await User(5);
        var second = await User(3);
        var training = await Class(3, Now.AddHours(1));
        var original = await Enrollment(owner, training, 3);
        var head = await Enrollment(first, training, 5, "queued", Now.AddMinutes(-2));
        await Enrollment(second, training, 3, "queued", Now.AddMinutes(-1));

        await EnrollmentCancelAcceptanceTests.ReadCancellation(Cancel(owner, original.Id), original.Id, 0);
        var promoted = (await Enrollments(training, "active")).Single();
        Assert.AreEqual(second.Id, promoted.UserId);
        Assert.AreEqual(3, promoted.Seats);
        Assert.AreEqual(head.Id, (await Enrollments(training, "queued")).Single().Id);
        Assert.AreEqual(0, await FreeSeats(training));
        Assert.AreEqual(4, await Visits(owner));
        Assert.AreEqual(5, await Visits(first));
        Assert.AreEqual(0, await Visits(second));
    }
}
